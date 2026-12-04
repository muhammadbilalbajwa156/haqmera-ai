"""Fast semantic lookup in the reviewed answer bank, before any free model answer.

Every sample question ("ask") of the bank is embedded once, offline, into ``kb_index.json`` (see
``scripts/build_kb_index.py``). At request time the worker's words are embedded (about 0.4 s) and compared with
every ask. A clear match answers at once; a near match lets the small model pick one of the closest few entries
or none (about 0.5-1 s). The answer text always comes from the reviewed bank, never from the model.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any

from haqmera.assistant.knowledge import KnowledgeBase, legal, pick_entry
from haqmera.config import AIProvider, Settings, get_settings
from haqmera.core.interfaces import ExecutionContext

log = logging.getLogger(__name__)

INDEX_PATH = Path(__file__).with_name("kb_index.json")
MODEL = "text-multilingual-embedding-002"
LOCATION = "asia-south1"
DIMENSIONS = 256
SURE = 0.90  # at or above this, with a clear lead, the closest entry is the answer
NEAR = 0.78  # between NEAR and SURE the small model chooses among the closest entries, or none
_LEAD = 0.03
_CANDIDATES = 6
_EMBED_TIMEOUT = 1.5
_PICK_TIMEOUT = 2.5
# Online non-Gemini text embeddings, USD per 1,000 input characters. Retrieved 2026-12-04.
# https://cloud.google.com/model-garden/pricing#embedding-models
_EMBED_PRICE_PER_1000 = 0.000025


def ask_key(text: str) -> str:
    return hashlib.sha1(" ".join(text.split()).casefold().encode(), usedforsecurity=False).hexdigest()[:16]


def encode(vector: list[float]) -> str:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return base64.b64encode(bytes((round(v / norm * 127) & 0xFF) for v in vector)).decode()


def _decode(text: str) -> tuple[float, ...]:
    raw = base64.b64decode(text)
    values = [b - 256 if b > 127 else b for b in raw]
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return tuple(v / norm for v in values)


class SemanticIndex:
    """Ask vectors joined to the current bank: asks missing from the index are simply not searched semantically."""

    def __init__(self, kb: KnowledgeBase, stored: dict[str, str]) -> None:
        self.rows: list[tuple[str, tuple[float, ...]]] = []
        for entry in kb.entries:
            for ask in entry.asks:
                vector = stored.get(ask_key(ask))
                if vector is not None:
                    self.rows.append((entry.id, _decode(vector)))

    def nearest(self, query: list[float], limit: int = _CANDIDATES) -> list[tuple[str, float]]:
        norm = math.sqrt(sum(v * v for v in query)) or 1.0
        q = [v / norm for v in query]
        best: dict[str, float] = {}
        for entry_id, vector in self.rows:
            score = sum(a * b for a, b in zip(q, vector, strict=False))
            if score > best.get(entry_id, -1.0):
                best[entry_id] = score
        return sorted(best.items(), key=lambda item: -item[1])[:limit]


_INDEX: SemanticIndex | None = None
_INDEX_KB: int | None = None
_CLIENT: Any = None
_CLIENT_PROJECT: str | None = None


def semantic_index(kb: KnowledgeBase) -> SemanticIndex | None:
    global _INDEX, _INDEX_KB
    if _INDEX is None or _INDEX_KB != id(kb):
        try:
            stored = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if stored.get("model") != MODEL or stored.get("dimensions") != DIMENSIONS:
            return None
        _INDEX, _INDEX_KB = SemanticIndex(kb, stored.get("vectors", {})), id(kb)
    return _INDEX if _INDEX.rows else None


async def embed_query(
    text: str, *, settings: Settings | None = None, ctx: ExecutionContext | None = None
) -> list[float] | None:
    """The worker's words as a vector, or None when embedding is not configured or too slow."""
    global _CLIENT, _CLIENT_PROJECT

    try:
        settings = settings or get_settings()
    except Exception:
        return None
    if settings.ai_provider != AIProvider.VERTEX or not settings.google_cloud_project:
        return None
    try:
        from google import genai
        from google.genai import types

        query = text[:300]
        if ctx is not None:
            ctx.charge_tool("knowledge_embedding")
            if reserve := getattr(ctx, "reserve_tool_cost", None):
                reserve(len(query.encode()) * _EMBED_PRICE_PER_1000 / 1000)
            if check := getattr(ctx, "before_model_dispatch", None):
                await check()
        if _CLIENT is None or _CLIENT_PROJECT != settings.google_cloud_project:
            _CLIENT = genai.Client(
                vertexai=True,
                project=settings.google_cloud_project,
                location=LOCATION,
                http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
            )
            _CLIENT_PROJECT = settings.google_cloud_project
        result = await asyncio.wait_for(
            _CLIENT.aio.models.embed_content(
                model=MODEL,
                contents=query,
                config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY", output_dimensionality=DIMENSIONS),
            ),
            timeout=_EMBED_TIMEOUT,
        )
        return list(result.embeddings[0].values)
    except Exception as exc:  # the lexical matcher and the small model still answer
        log.warning("knowledge embedding unavailable: %s", type(exc).__name__)
        return None


async def rank_matches(
    kb: KnowledgeBase, text: str, *, settings: Settings | None = None, ctx: ExecutionContext | None = None
) -> list[tuple[str, float]]:
    if not text.strip() or legal(text):
        return []
    if entry_id := _exact_entry_id(kb, text):
        return [(entry_id, 1.0)]
    if settings is not None and settings.ai_provider != AIProvider.VERTEX:
        return []
    index = semantic_index(kb)
    query = await embed_query(text, settings=settings, ctx=ctx) if index is not None else None
    return index.nearest(query) if index is not None and query is not None else []


def _exact_entry_id(kb: KnowledgeBase, text: str) -> str | None:
    match = kb.fast_match(text)
    return match.entry.id if match is not None and match.score == 1.0 else None


def clear_match(found: list[tuple[str, float]]) -> str | None:
    """A high-scoring entry with a clear lead over the next distinct answer."""
    if found and found[0][1] >= SURE and (len(found) == 1 or found[0][1] - found[1][1] >= _LEAD):
        return found[0][0]
    return None


async def smart_pick(
    llm: Any,
    kb: KnowledgeBase,
    text: str,
    *,
    ranked: list[tuple[str, float]] | None = None,
    settings: Settings | None = None,
    ctx: ExecutionContext | None = None,
) -> str | None:
    """The bank entry that answers ``text``, or None. Rights and law questions are left to the Rights agent."""
    if not text.strip() or legal(text):
        return None
    if ranked is not None and (entry_id := _exact_entry_id(kb, text)):
        return entry_id
    found = await rank_matches(kb, text, settings=settings, ctx=ctx) if ranked is None else ranked
    if not found:
        # No usable similarity ranking: asking a model to choose among the whole catalogue is slow and often times
        # out, so the honest "not sure" reply is better than a late or guessed answer.
        return None
    if found[0][1] < NEAR:
        return None
    if entry_id := clear_match(found):
        return entry_id
    if llm is None:
        return None
    shortlist = [kb.by_id[entry_id] for entry_id, score in found if score >= NEAR - 0.05]
    try:
        return await asyncio.wait_for(pick_entry(llm, kb, text, shortlist), timeout=_PICK_TIMEOUT)
    except Exception:
        return None
