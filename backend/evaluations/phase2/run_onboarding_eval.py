"""Replay labelled onboarding conversations through the HTTP API with mock extraction or real Vertex Gemini."""

import argparse
import os
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Literal
from unittest.mock import patch

from pydantic import BaseModel

from evaluations.phase2.fakes import MODEL_FAILURES, ExtractionFake
from evaluations.phase2.http import ONBOARDING_CONSENTS, Worker, assert_error, make_client, settings_for, worker_for
from evaluations.reporting import summarize_usage, timing_summary, write_reports
from haqmera.core.interfaces import ModelUsage
from haqmera.runtime.context import RequestExecutionContext

EVALUATIONS = Path(__file__).resolve().parents[1]
DATASET = EVALUATIONS / "datasets" / "onboarding_scenarios.jsonl"
RESULTS = EVALUATIONS / "results"
JOB_FIELDS = {
    "occupation": "occupation",
    "province": "province",
    "district": "district",
    "employment_type": "employment_type",
    "hours": "hours_per_day",
    "payment_schedule": "payment_schedule",
    "weekly_holidays": "weekly_holidays",
    "employer": "employer_name",
}


class UsageRecorder:
    """Observe the real request budget hook, including transport attempts and usage on invalid model output."""

    def __init__(self) -> None:
        self.attempts = 0
        self.usage: list[ModelUsage] = []

    def context_type(self) -> type[RequestExecutionContext]:
        recorder = self

        class ObservedContext(RequestExecutionContext):
            def charge_model_call(self, usage: ModelUsage | None = None) -> None:
                if usage is not None:
                    recorder.usage.append(usage)
                super().charge_model_call(usage)
                if usage is None:
                    recorder.attempts += 1

        return ObservedContext


class Turn(BaseModel, extra="forbid"):
    op: Literal["respond", "resume", "restart", "edit"] = "respond"
    request: dict
    next: str
    understood: dict | None = None
    error: bool = False
    mock_reply: dict | None = None
    mock_failure: Literal["quota", "unavailable"] | None = None

    @property
    def model_calls(self) -> int:
        return int(self.mock_reply is not None or self.mock_failure is not None)


class Scenario(BaseModel, extra="forbid"):
    id: str
    input_language: str
    tags: list[str]
    mock_only: bool = False
    turns: list[Turn]
    final_answers: dict
    skipped: list[str]


def load_dataset(path: Path) -> list[Scenario]:
    cases = [Scenario.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError("dataset must contain at least one scenario and unique IDs")
    return cases


def replay_turn(worker: Worker, turn: Turn, fake: ExtractionFake | None) -> dict:
    if turn.op == "resume":
        prior = worker.get("/onboarding/status")
        restarted = worker.send("POST", "/onboarding/start", turn.request)
        assert prior == restarted, "starting again changed a resumed draft"
        return restarted
    if turn.op == "restart":
        restarted = worker.send("POST", "/onboarding/start", turn.request)
        assert restarted["answered"] == 0 and not restarted["summary"], "restart retained draft data"
        return restarted
    if turn.op == "edit":
        return worker.send("POST", "/onboarding/confirm", turn.request)
    if fake is not None:
        if turn.mock_failure is not None:
            fake.replies.append(MODEL_FAILURES[turn.mock_failure]())
        elif turn.mock_reply is not None:
            fake.replies.append(turn.mock_reply)
    return worker.send("POST", "/onboarding/respond", turn.request)


def verify_persistence(worker: Worker, case: Scenario, review: dict) -> None:
    expected = case.final_answers
    assert review["step"] == "review" and review["status"] == "awaiting_confirmation", "review missing"
    assert review["answered"] == review["total"] == 11, "incorrect review progress"
    assert len(review["summary"]) == len(expected) - 1, "missing or extra review fields"
    memory = worker.get("/assistant/memory", params={"categories": ["onboarding_progress", "personal_profile"]})
    (draft,) = memory["onboarding_progress"]
    assert draft["user_id"] == worker.uid and memory["personal_profile"] is None, "draft escaped its scope"
    mismatched = sorted(
        key for key in draft["answers"].keys() | expected.keys() if draft["answers"].get(key) != expected.get(key)
    )
    assert not mismatched, f"final draft answers differ on {', '.join(mismatched)}"
    assert set(draft["skipped"]) == set(case.skipped), "skipped steps differ"
    assert_error(worker.request("POST", "/onboarding/confirm", json={"approved": True}), 403, "CONSENT_REQUIRED")
    assert worker.get("/employment") == [], "employment was saved before approval"
    completed = worker.send("POST", "/onboarding/confirm", {"approved": True, "consents": ONBOARDING_CONSENTS})
    assert completed["status"] == "completed", "approval did not complete onboarding"


def verify_confirmed_data(worker: Worker, expected: dict) -> None:
    profile = worker.get("/profile")
    assert profile["display_name"] == expected["name"] and profile["user_id"] == worker.uid, "saved profile differs"
    assert profile["consents"] == ONBOARDING_CONSENTS, "stored consents differ"
    assert profile["preferred_language"] == expected["language"] and profile["onboarding_completed"], (
        "profile state differs"
    )
    (employment,) = worker.get("/employment")
    assert employment["user_id"] == worker.uid and employment["is_primary"], "primary employment differs"
    for step, field in JOB_FIELDS.items():
        assert employment[field] == expected.get(step), f"saved employment differs on {step}"
    assert employment["start_date"] == expected["start_date"]["date"], "saved employment date differs"
    assert employment["wage_amount_pkr"] == expected["wage"]["amount"], "saved employment amount differs"
    assert employment["wage_period"] == expected["wage"]["period"], "saved employment period differs"
    prefs = worker.get("/preferences")
    assert prefs["preferences"]["language"] == expected["language"], "saved language differs"
    if expected["language"] == "pa":
        assert prefs["localisation"]["script"] == "native", "Punjabi script differs"


def evaluate(worker: Worker, case: Scenario, fake: ExtractionFake | None, recorder: UsageRecorder) -> dict:
    result = {"id": case.id, "input_language": case.input_language, "language": case.final_answers["language"]}
    if fake is None and case.mock_only:
        return {**result, "status": "skipped", "failure": "scenario requires a scripted provider fault"}
    start = perf_counter()
    attempts_at_start = recorder.attempts
    usage_at_start = len(recorder.usage)
    result.update(status="passed", completed=False)
    stage = "start"
    try:
        current = worker.send("POST", "/onboarding/start", {})
        assert current["step"] == "language" and current["answered"] == 0, "fresh draft did not ask for language"
        for index, turn in enumerate(case.turns, 1):
            stage = f"turn {index}"
            before_attempts = recorder.attempts
            current = replay_turn(worker, turn, fake)
            observed = recorder.attempts - before_attempts
            assert observed == current["model_calls"] == turn.model_calls, (
                f"expected {turn.model_calls} model call(s), observed {observed} "
                f"and API reported {current['model_calls']}"
            )
            assert current["step"] == turn.next, f"expected step {turn.next}, got {current['step']}"
            assert bool(current["error"]) == turn.error, "validation outcome differs"
            if turn.understood is not None:
                assert current["understood"] == turn.understood, "extracted answer differs"
            if current["localisation"]["language"] == "pa":
                assert (
                    current["localisation"]["script"] == "native" and current["localisation"]["direction"] == "rtl"
                ), "Punjabi output was not identified as Shahmukhi"
        stage = "review and approval"
        verify_persistence(worker, case, current)
        result["completed"] = True
        stage = "confirmed data"
        verify_confirmed_data(worker, case.final_answers)
    except (AssertionError, KeyError, ValueError) as exc:
        result.update(
            status="failed",
            failure=f"{stage}: {exc}" if isinstance(exc, AssertionError) else f"{stage}: invalid result shape",
        )
    finally:
        if fake is not None:
            fake.replies.clear()
    return {
        **result,
        "model_calls": recorder.attempts - attempts_at_start,
        "latency_ms": (perf_counter() - start) * 1000,
        "provider_usage": summarize_usage(
            recorder.usage[usage_at_start:] if fake is None else [], recorder.attempts - attempts_at_start
        ),
    }


def accuracy(results: list[dict], group_by: str) -> dict:
    groups = sorted({row[group_by] for row in results})
    report = {}
    for group in groups:
        counts = Counter(row["status"] for row in results if row[group_by] == group)
        scored = counts["passed"] + counts["failed"]
        report[group] = {
            "passed": counts["passed"],
            "scored": scored,
            "skipped": counts["skipped"],
            "accuracy": counts["passed"] / scored if scored else None,
        }
    return report


def run(mode: str, cases: list[Scenario]) -> dict:
    settings = settings_for(mode)
    client, _ = make_client(settings)
    fake = ExtractionFake() if mode == "mock" else None
    recorder = UsageRecorder()
    with client, patch("haqmera.api.agent.RequestExecutionContext", recorder.context_type()):
        if fake is None:
            results = [evaluate(worker_for(client, c.id, settings), c, fake, recorder) for c in cases]
        else:
            with patch("haqmera.api.assistant._llm", return_value=fake):
                results = [evaluate(worker_for(client, c.id, settings), c, fake, recorder) for c in cases]
    completed = [row["model_calls"] for row in results if row.get("completed")]
    provider_usage = recorder.usage if mode == "live" else []
    return {
        "mode": mode,
        "counts": dict(Counter(row["status"] for row in results)),
        "output_language": accuracy(results, "language"),
        "input_language": accuracy(results, "input_language"),
        "latency": timing_summary([row["latency_ms"] for row in results if "latency_ms" in row]),
        "completed_onboardings": len(completed),
        "model_calls_per_completed_onboarding": sum(completed) / len(completed) if completed else None,
        "provider_usage": {
            **summarize_usage(provider_usage, recorder.attempts),
            "models": sorted({usage.model for usage in provider_usage}),
        },
        "results": results,
    }


def markdown(report: dict) -> str:
    lines = [f"# Phase 2 onboarding ({report['mode']})", ""]
    counts = report["counts"]
    lines.append(
        f"Passed {counts.get('passed', 0)}, failed {counts.get('failed', 0)}, skipped {counts.get('skipped', 0)}."
    )
    lines.append(f"Completed {report['completed_onboardings']} onboardings.")
    average = report["model_calls_per_completed_onboarding"]
    if average is not None:
        lines.append(f"Average model calls per completed onboarding were {average:.3f}.")
    latency = report["latency"]
    if latency["p50_ms"] is not None:
        lines.append(
            f"End-to-end scenario latency was {latency['p50_ms']:.2f} ms p50 and {latency['p95_ms']:.2f} ms p95."
        )
    usage = report["provider_usage"]
    estimated = usage["estimated_cost_usd"]
    if estimated is None:
        lines.append("Provider cost estimate unavailable.")
    else:
        lines.append(f"Estimated USD {estimated:.6f} across {usage['estimated_cost_usd_coverage']} priced calls.")
    lines.extend(
        [f"Provider usage was available for {usage['calls_with_usage']} of {usage['calls_attempted']} attempts.", ""]
    )
    for title, key in [("Output language", "output_language"), ("Input language and script", "input_language")]:
        lines.extend([f"## {title}", "", "| Group | Passed / scored | Skipped | Accuracy |", "|---|---:|---:|---:|"])
        for name, bucket in report[key].items():
            rate = f"{bucket['accuracy']:.1%}" if bucket["accuracy"] is not None else "—"
            lines.append(f"| {name} | {bucket['passed']} / {bucket['scored']} | {bucket['skipped']} | {rate} |")
        lines.append("")
    lines.extend(["## Scenarios", "", "| ID | Input group | Result | Model calls |", "|---|---|---|---:|"])
    for row in report["results"]:
        outcome = row.get("failure", row["status"]).replace("|", "\\|")
        lines.append(f"| {row['id']} | {row['input_language']} | {outcome} | {row.get('model_calls', '—')} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output-dir", type=Path, default=RESULTS)
    args = parser.parse_args()
    if args.mode == "live" and (
        os.environ.get("AI_PROVIDER") != "vertex" or not os.environ.get("GOOGLE_CLOUD_PROJECT")
    ):
        parser.error("live mode requires AI_PROVIDER=vertex and GOOGLE_CLOUD_PROJECT, with Vertex ADC configured")
    try:
        cases = load_dataset(args.dataset)
    except (OSError, ValueError):
        parser.error("dataset could not be read or has invalid rows")
    report = run(args.mode, cases)
    paths = write_reports(args.output_dir, f"onboarding-{args.mode}", report, markdown(report))
    print(f"{report['counts']}. Reports written to {paths[0]} and {paths[1]}.")
    return int(bool(report["counts"].get("failed")))


if __name__ == "__main__":
    raise SystemExit(main())
