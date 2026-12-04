"""Resolve provider passages to locally verified legal text and citation metadata."""

import gzip
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from html import unescape
from pathlib import Path

from pydantic import HttpUrl

from haqmera.legal.library.config import LegalLibrarySettings
from haqmera.legal.library.query import SearchPlan, source_id_in_path, tokens
from haqmera.legal.library.sources import CODE, CODE_STATUS, DOCUMENTS, NOTICE, source_record, verified_files
from haqmera.schemas.common import StrictModel
from haqmera.schemas.rights import VerificationStatus

_MIN_ANCHOR_WORDS = 6
MAX_QUOTE_CHARS = 2400
_MAX_CHUNK_CHARS = 12_000
_TAG = re.compile(r"</?[A-Za-z][^>]{0,80}>")
_INDEX_PATH = Path(__file__).with_name("official_text.json.gz")


class Passage(StrictModel):
    passage_id: str
    source_id: str
    document_title: str
    section: str | None
    subsection: str | None
    page_start: int
    page_end: int
    quote: str
    verification_status: VerificationStatus
    applicability: str | None = None
    applicability_label: str | None = None
    source_url: HttpUrl
    source_sha256: str
    last_verified: date
    publication_date: date | None
    effective_date: date | None
    effective_to: date | None


@dataclass(frozen=True, slots=True)
class Block:
    source_id: str
    section: str
    subsection: str
    heading: str
    page_start: int
    page_end: int
    text: str

    @property
    def address(self) -> tuple[str, str, str]:
        return self.source_id, self.section, self.subsection

    def passage(self, index: int) -> Passage:
        code = self.source_id == CODE
        record = source_record(self.source_id)
        return Passage(
            passage_id=f"{self.source_id}:{index}",
            source_id=self.source_id,
            document_title=record.title,
            section=self.section or None,
            subsection=self.subsection or None,
            page_start=self.page_start,
            page_end=self.page_end,
            quote=self.text,
            verification_status=VerificationStatus.UNVERIFIED if code else record.verification_status,
            applicability=CODE_STATUS if code else None,
            source_url=record.official_url,
            source_sha256=record.content_sha256,
            last_verified=record.last_verified,
            publication_date=record.publication_date,
            effective_date=None if code else record.effective_date,
            effective_to=None if code else record.effective_to,
        )


def _anchors(text: str) -> Iterator[tuple[str, ...]]:
    words = tokens(text)
    return (words[i : i + _MIN_ANCHOR_WORDS] for i in range(len(words) - _MIN_ANCHOR_WORDS + 1))


def _chunk_source(chunk: dict, settings: LegalLibrarySettings) -> str | None:
    path = chunk.get("name")
    if not isinstance(path, str):
        return None
    document_path, separator, chunk_id = path.rpartition("/chunks/")
    if not separator or not re.fullmatch(r"[A-Za-z0-9._-]{1,256}", chunk_id):
        return None
    key = source_id_in_path(document_path, settings)
    metadata = chunk.get("documentMetadata", {})
    if not key or not isinstance(metadata, dict):
        return None
    uri = metadata.get("uri")
    return key if uri is None or uri == f"gs://{settings.bucket}/{DOCUMENTS[key].index_filename}" else None


def _page_range(chunk: dict) -> tuple[int, int] | None:
    span = chunk.get("pageSpan")
    if span is None:
        return None
    if isinstance(span, dict):
        start, end = span.get("pageStart"), span.get("pageEnd")
        if type(start) is int and type(end) is int and 1 <= start <= end <= 500:
            return start, end
    return (0, 0)


def _chunks(response: dict) -> Iterator[dict]:
    rows = response.get("results", [])
    if isinstance(rows, list):
        for row in rows[:12]:
            if isinstance(row, dict) and isinstance(chunk := row.get("chunk"), dict):
                yield chunk


class Corpus:
    def __init__(self, blocks: dict[str, tuple[Block, ...]]) -> None:
        self.blocks = blocks
        self.anchors: dict[str, dict[tuple[str, ...], list[int]]] = {}
        self.words: dict[str, list[set[str]]] = {}
        for source_id, entries in blocks.items():
            postings = defaultdict(list)
            for index, block in enumerate(entries):
                for phrase in set(_anchors(block.text)):
                    postings[phrase].append(index)
            self.anchors[source_id] = postings
            self.words[source_id] = [set(tokens(f"{block.heading} {block.text}")) for block in entries]

    def eligible(self, block: Block, plan: SearchPlan) -> bool:
        if len(block.text) > MAX_QUOTE_CHARS or not plan.allows(*block.address):
            return False
        if block.source_id == NOTICE and plan.year not in (None, 2025):
            return False
        return block.source_id != CODE or plan.year is None or plan.year >= 2026

    def match(self, response: dict, plan: SearchPlan, settings: LegalLibrarySettings) -> list[Passage]:
        scores: dict[tuple[str, int], tuple[int, ...]] = {}
        for rank, chunk in enumerate(_chunks(response)):
            source_id = _chunk_source(chunk, settings)
            text = chunk.get("content")
            if not source_id or not isinstance(text, str) or len(text) > _MAX_CHUNK_CHARS:
                continue
            page = _page_range(chunk)
            counts = Counter()
            for phrase in set(_anchors(_TAG.sub("", unescape(text)))):
                counts.update(self.anchors[source_id].get(phrase, ()))
            for index, count in counts.items():
                block = self.blocks[source_id][index]
                if not self.eligible(block, plan):
                    continue
                if page and (block.page_start > page[1] or block.page_end < page[0]):
                    continue
                focus = len(plan.focus & self.words[source_id][index])
                if not (plan.section or plan.targets or focus):
                    continue
                target_order = next(
                    (
                        -i
                        for i, (source, section, sub) in enumerate(plan.targets)
                        if (source, section) == block.address[:2] and (not sub or sub == block.subsection)
                    ),
                    0,
                )
                if not plan.section and not plan.targets and focus < min(2, len(plan.focus)):
                    continue
                score = source_id != CODE, target_order, focus, -rank, count, -index
                key = source_id, index
                scores[key] = max(scores.get(key, score), score)
        return self.top_passages(scores, settings.max_passages)

    def top_passages(self, scores: dict[tuple[str, int], tuple[int, ...]], limit: int) -> list[Passage]:
        ordered = sorted(scores, key=lambda key: (scores[key], key), reverse=True)
        seen_sections: set[tuple[str, str]] = set()
        selected = []
        for key, index in ordered:
            block = self.blocks[key][index]
            section_key = (key, block.section)
            if section_key in seen_sections:
                continue
            if key == CODE and selected and selected[0].source_id != CODE:
                continue
            selected.append(block.passage(index))
            seen_sections.add(section_key)
            if len(selected) == limit:
                break
        return selected


@lru_cache(maxsize=1)
def load_corpus() -> Corpus:
    verified_files()
    data = json.loads(gzip.decompress(_INDEX_PATH.read_bytes()))
    if data.keys() != DOCUMENTS.keys():
        raise ValueError("Bundled quotation index differs from the official document allowlist")
    return Corpus({key: tuple(Block(key, *row) for row in rows) for key, rows in data.items()})
