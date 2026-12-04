"""Run reproducible randomized HTTP checks on greeting facts, source IDs, and displayed numbers."""

import argparse
from collections import Counter
from pathlib import Path
from random import Random
from time import perf_counter

from evaluations.phase2.greeting_checks import check_briefing, greeting, random_case, seed
from evaluations.phase2.http import make_client, settings_for, worker_for
from evaluations.reporting import timing_summary, write_reports
from haqmera.schemas.common import pakistan_today

RESULTS = Path(__file__).resolve().parents[1] / "results"


def run(case_count: int, seed_value: int) -> dict:
    rng = Random(seed_value)
    today = pakistan_today()
    settings = settings_for("mock")
    client, repo = make_client(settings)
    results = []
    latencies = []
    with client:
        for index in range(case_count):
            uid = f"greeting-eval-{index:04d}"
            worker = worker_for(client, uid, settings)
            case = random_case(rng, uid, today)
            client.portal.call(seed, repo, uid, case)
            result = {"id": uid, "language": case.language, "script": case.script, "passed": True}
            start = perf_counter()
            try:
                briefing = greeting(worker)
                check_briefing(briefing, case)
            except (AssertionError, KeyError) as exc:
                result.update(
                    passed=False, failure=str(exc) if isinstance(exc, AssertionError) else "unknown source ID"
                )
            latencies.append((perf_counter() - start) * 1000)
            results.append(result)
    return {
        "mode": "mock",
        "seed": seed_value,
        "pakistan_date": today.isoformat(),
        "cases": case_count,
        "passed": sum(result["passed"] for result in results),
        "failures": dict(Counter(result["failure"] for result in results if not result["passed"])),
        "latency": timing_summary(latencies),
        "results": results,
    }


def markdown(report: dict) -> str:
    lines = [
        "# Phase 2 greeting fidelity",
        "",
        f"Passed {report['passed']} of {report['cases']} mock HTTP cases with seed {report['seed']}.",
        f"Pakistan date {report['pakistan_date']}.",
        f"Local request and oracle latency was {report['latency']['p50_ms']:.2f} ms p50 "
        f"and {report['latency']['p95_ms']:.2f} ms p95.",
        "",
        "| Case | Locale | Result |",
        "|---|---|---|",
    ]
    for result in report["results"]:
        outcome = "Pass" if result["passed"] else result["failure"]
        lines.append(f"| {result['id']} | {result['language']}/{result['script']} | {outcome} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["mock"], default="mock")
    parser.add_argument("--cases", type=int, default=240)
    parser.add_argument("--seed", type=int, default=20261129)
    parser.add_argument("--output-dir", type=Path, default=RESULTS)
    args = parser.parse_args()
    if args.cases < 200:
        parser.error("--cases must be at least 200")
    report = run(args.cases, args.seed)
    paths = write_reports(args.output_dir, "greeting-mock", report, markdown(report))
    print(f"{report['passed']}/{report['cases']} passed. Reports written to {paths[0]} and {paths[1]}.")
    return int(report["passed"] != report["cases"])


if __name__ == "__main__":
    raise SystemExit(main())
