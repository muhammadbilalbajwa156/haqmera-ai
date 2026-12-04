"""Evaluate the production wage calculator and number parser against literal goldens."""

import argparse
import time
from pathlib import Path
from types import ModuleType

from evaluations.data import RESULTS, NumberCase, WageCase, load_jsonl
from evaluations.reporting import timing_summary, write_reports


def check_wage(case: WageCase, calculator: ModuleType) -> list[str]:
    if comparison := case.comparison:
        actual = calculator.compare_wage(comparison.entry, comparison.employment)
        expected = comparison.expected
    else:
        summary = case.summary
        assert summary is not None
        actual = calculator.summarize_wages("eval-worker", summary.entries, summary.employment)
        expected = summary.expected
    return [field for field, value in expected.model_dump().items() if getattr(actual, field) != value]


def check_number(case: NumberCase, parser: ModuleType) -> list[str]:
    value = parser.parse_amount(case.text)
    # Decimal equality alone would permit int/float results for many of these cases.
    return ["number"] if type(value) is not type(case.expected) or value != case.expected else []


def run(output: Path) -> int:
    try:
        from haqmera.tools import number_parser, wage_calculator
    except ModuleNotFoundError as error:
        raise SystemExit(
            f"Wage evaluation requires the integrated calculator and number parser ({error.name})."
        ) from None
    except ImportError:
        raise SystemExit("Wage evaluation requires the integrated calculator and number parser.") from None

    groups = {
        "wage": [(case, check_wage, wage_calculator) for case in load_jsonl("wage_golden.jsonl", WageCase)],
        "number": [(case, check_number, number_parser) for case in load_jsonl("numbers_golden.jsonl", NumberCase)],
    }
    report = {}
    lines = [
        "# Deterministic wage and number evaluation",
        "",
        "| Suite | Passed | Failed | p50 ms | p95 ms |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    failure_count = 0
    for group, cases in groups.items():
        timings = []
        failures = []
        for case, check, module in cases:
            start = time.perf_counter()
            mismatches = check(case, module)
            timings.append((time.perf_counter() - start) * 1000)
            if mismatches:
                failures.append({"id": case.id, "mismatched_fields": mismatches})
        passed = len(cases) - len(failures)
        timing = timing_summary(timings)
        report[group] = {"passed": passed, "failed": len(failures), "failures": failures, **timing}
        lines.append(f"| {group} | {passed} | {len(failures)} | {timing['p50_ms']:.4f} | {timing['p95_ms']:.4f} |")
        failure_count += len(failures)

    for group, result in report.items():
        if result["failures"]:
            lines.extend(["", f"## {group} mismatches", ""])
            lines.extend(f"- {row['id']} ({', '.join(row['mismatched_fields'])})" for row in result["failures"])
    for path in write_reports(output, "wage-eval", report, "\n".join(lines)):
        print(path)
    return int(failure_count > 0)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=RESULTS)
    raise SystemExit(run(cli.parse_args().output))


if __name__ == "__main__":
    main()
