from dataclasses import dataclass, field
from decimal import Decimal
from time import monotonic

from google.genai.types import UsageMetadata

from haqmera.voice_live.config import INPUT_RATE, OUTPUT_RATE

# Gemini 3.8 Live, regional, USD per million tokens, retrieved 2026-12-01.
# https://cloud.google.com/model-garden/pricing
_INPUT_TEXT = Decimal("0.75")
_INPUT_AUDIO = Decimal("3")
_OUTPUT_TEXT = Decimal("4.50")
_OUTPUT_AUDIO = Decimal("12")


def _cost(total: int, details: list, text_rate: Decimal, audio_rate: Decimal) -> Decimal:
    # Price unclassified tokens at the higher rate so incomplete breakdowns err upward.
    text = min(total, sum(item.token_count or 0 for item in details if item.modality == "TEXT"))
    return (text * text_rate + (total - text) * audio_rate) / 1_000_000


@dataclass(slots=True)
class Usage:
    started: float = field(default_factory=monotonic)
    input_bytes: int = 0
    output_bytes: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    metadata_events: int = 0
    turns: int = 0
    tool_calls: int = 0
    rights_calls: int = 0
    tool_model_calls: int = 0
    reconnects: int = 0
    setup_ms: float | None = None
    first_audio_ms: float | None = None
    turn_started: float | None = None
    estimated_live_cost: Decimal = Decimal(0)
    estimated_tool_cost: Decimal = Decimal(0)
    caption_calls: int = 0
    estimated_caption_cost: Decimal = Decimal(0)
    tool_cost_complete: bool = True
    gate_blocks: int = 0
    gate_unverified_chunks: int = 0
    gate_max_hold_ms: float = 0.0

    def record(self, metadata: UsageMetadata) -> None:
        prompt = metadata.prompt_token_count or 0
        response = metadata.response_token_count or 0
        tool = metadata.tool_use_prompt_token_count or 0
        thoughts = metadata.thoughts_token_count or 0
        # A total with no breakdown is still billable. Conservatively price the unknown remainder as audio output.
        unknown = max(0, (metadata.total_token_count or 0) - prompt - response - tool - thoughts)
        self.metadata_events += 1
        self.input_tokens += prompt + tool
        self.output_tokens += response + unknown
        self.thinking_tokens += thoughts
        self.estimated_live_cost += (
            _cost(prompt, metadata.prompt_tokens_details or [], _INPUT_TEXT, _INPUT_AUDIO)
            + _cost(tool, metadata.tool_use_prompt_tokens_details or [], _INPUT_TEXT, _INPUT_AUDIO)
            + _cost(response, metadata.response_tokens_details or [], _OUTPUT_TEXT, _OUTPUT_AUDIO)
            + (thoughts * _OUTPUT_TEXT + unknown * _OUTPUT_AUDIO) / 1_000_000
        )

    @property
    def known_cost(self) -> Decimal:
        return self.estimated_live_cost + self.estimated_tool_cost + self.estimated_caption_cost

    def snapshot(self) -> dict:
        return {
            "duration_ms": round((monotonic() - self.started) * 1000, 1),
            "setup_ms": self.setup_ms,
            "first_audio_ms": self.first_audio_ms,
            "input_audio_seconds": self.input_bytes / (2 * INPUT_RATE),
            "output_audio_seconds": self.output_bytes / (2 * OUTPUT_RATE),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "thinking_tokens": self.thinking_tokens,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
            "tool_model_calls": self.tool_model_calls,
            "reconnects": self.reconnects,
            "caption_calls": self.caption_calls,
            "estimated_caption_usd": float(self.estimated_caption_cost),
            "estimated_live_usd": float(self.estimated_live_cost) if self.metadata_events else None,
            "estimated_tool_usd": float(self.estimated_tool_cost) if self.tool_cost_complete else None,
            "gate_blocks": self.gate_blocks,
            "gate_unverified_chunks": self.gate_unverified_chunks,
            "gate_max_hold_ms": self.gate_max_hold_ms,
        }
