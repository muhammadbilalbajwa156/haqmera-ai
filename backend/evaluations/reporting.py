"""Write sanitized evaluation artifacts and summarize timed observations."""

import json
from datetime import UTC, datetime
from math import ceil, fsum
from pathlib import Path

from haqmera.core.interfaces import ModelUsage


def timing_summary(samples: list[float]) -> dict[str, float | None]:
    ordered = sorted(samples)
    return {
        f"p{percentile}_ms": ordered[ceil(len(ordered) * percentile / 100) - 1] if ordered else None
        for percentile in (50, 95)
    }


def summarize_usage(usages: list[ModelUsage], attempted_calls: int) -> dict:
    fields = {
        "input_tokens": [item.input_tokens for item in usages],
        "output_tokens": [item.output_tokens for item in usages],
        "thinking_tokens": [item.thinking_tokens for item in usages],
        "estimated_cost_usd": [item.estimated_cost_usd for item in usages],
    }
    result = {"calls_attempted": attempted_calls, "calls_with_usage": len(usages)}
    for name, observations in fields.items():
        reported = [observation for observation in observations if observation is not None]
        result[name] = (fsum(reported) if name == "estimated_cost_usd" else sum(reported)) if reported else None
        result[f"{name}_coverage"] = len(reported)
    return result


def write_reports(output_dir: Path, prefix: str, report: dict, markdown: str) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    base = output_dir / f"{prefix}-{stamp}"
    json_path, markdown_path = base.with_suffix(".json"), base.with_suffix(".md")
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown.rstrip() + "\n", encoding="utf-8")
    return json_path, markdown_path
