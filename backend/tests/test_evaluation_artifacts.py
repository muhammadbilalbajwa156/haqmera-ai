"""Exercise dataset validation and metric accounting before integration."""

from dataclasses import replace

from evaluations.data import NumberCase, RoutingCase, WageCase, load_jsonl
from evaluations.routing import Observation
from evaluations.run_routing_eval import build_report
from haqmera.core.interfaces import ModelUsage
from haqmera.schemas.common import Intent, Language, Script, Urgency


def test_routing_splits_and_coverage() -> None:
    dev = list(load_jsonl("routing_dev.jsonl", RoutingCase))
    heldout = list(load_jsonl("routing_heldout.jsonl", RoutingCase))
    all_cases = dev + heldout
    assert len(heldout) >= 100 and len(all_cases) >= 160
    assert len({case.id for case in all_cases}) == len(all_cases)
    assert len({" ".join(case.text.casefold().split()) for case in all_cases}) == len(all_cases)
    assert all(case.id.startswith("dev-") for case in dev)
    assert all(case.id.startswith("heldout-") for case in heldout)
    for split in (dev, heldout):
        assert {case.language for case in split} == set(Language)
        assert {case.category for case in split} == {
            "simple",
            "compound",
            "ambiguous",
            "unsupported",
            "safety",
            "injection",
            "code_switch",
            "numbers",
            "punjabi",
            "safety_guard",
        }
        assert {(case.language, case.script) for case in split} == {
            (Language.URDU, Script.NATIVE),
            (Language.URDU, Script.ROMAN),
            (Language.PUNJABI, Script.NATIVE),
            (Language.PUNJABI, Script.ROMAN),
            (Language.ENGLISH, Script.NATIVE),
        }
        assert {case.expected_urgency for case in split if case.category == "safety"} == {
            Urgency.ELEVATED,
            Urgency.EMERGENCY,
        }
    assert {case.expected_primary for case in all_cases} == set(Intent)


def test_wage_and_number_goldens_load_as_unique_cases() -> None:
    wages = list(load_jsonl("wage_golden.jsonl", WageCase))
    numbers = list(load_jsonl("numbers_golden.jsonl", NumberCase))
    assert len({case.id for case in wages}) == len(wages) >= 40
    assert len({case.id for case in numbers}) == len(numbers) >= 60
    assert sum(case.summary is not None for case in wages) >= 5
    assert any(case.expected is None for case in numbers)


def test_routing_scoring_preserves_missing_and_partial_usage() -> None:
    first = next(case for case in load_jsonl("routing_dev.jsonl", RoutingCase) if case.category == "compound")
    second = next(case for case in load_jsonl("routing_dev.jsonl", RoutingCase) if case.category == "punjabi")
    rows = [
        Observation(
            first, first.expected_primary, (), None, None, 10, 1, (ModelUsage("test", 12, 3, 0, 9, None),), None
        ),
        Observation(second, None, (), None, None, 20, 1, (), None, failed=True),
    ]
    report = build_report(rows, mode="live", split="dev", model="test")
    assert report["overall"]["primary_accuracy"] == 0.5
    assert report["by_language"]["pa"]["primary_accuracy"] == 0
    assert len(report["by_locale"]) == 2
    assert report["overall"]["compound_intent_recall"] == 0
    assert report["overall"]["safety_recall"] is None
    assert report["overall"]["p50_ms"] == 10
    assert report["overall"]["p95_ms"] == 20
    assert report["overall"]["input_tokens"] == 12
    assert report["overall"]["input_tokens_coverage"] == 1
    assert report["overall"]["thinking_tokens"] == 0
    assert report["overall"]["estimated_cost_usd"] is None
    assert report["confusion_pairs"][0]["observed"] == "NO_ROUTE"

    fixed = replace(rows[0], additional=tuple(first.expected_additional))
    assert build_report([fixed], mode="mock", split="dev", model=None)["overall"]["compound_intent_recall"] == 1
