"""Run deterministic scenarios or a bounded Google Cloud round-trip probe."""

import argparse
import asyncio
import json
import os

from evaluations.phase6.live import CLIPS, round_trip
from evaluations.phase6.mock import dataset, exercise
from haqmera.schemas.common import utcnow


async def run(mode: str, project: str | None) -> int:
    if mode == "live":
        if not project:
            raise ValueError("Supply --project or VOICE_LIVE_PROJECT for the paid live run.")
        results = []
        for clip in CLIPS:
            try:
                results.append(await round_trip(project, clip))
            except RuntimeError as exc:
                results.append({"language": clip.language, "status": "error", "error": str(exc)})
        passed = sum(record["status"] == "ok" and record["recognized_pkr"] == "1500" for record in results)
    else:
        results = []
        for scenario in dataset():
            try:
                await exercise(scenario)
            except (AssertionError, ValueError, KeyError, TypeError) as exc:
                results.append({"id": scenario["id"], "status": "failed", "exception_type": type(exc).__name__})
            else:
                results.append({"id": scenario["id"], "status": "ok"})
        passed = sum(record["status"] == "ok" for record in results)
    print(
        json.dumps(
            {
                "mode": mode,
                "date": utcnow().date().isoformat(),
                "passed": passed,
                "total": len(results),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return int(passed != len(results))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--project", default=os.getenv("VOICE_LIVE_PROJECT"))
    args = parser.parse_args()
    if args.mode == "live" and not args.project:
        parser.error("Supply --project or VOICE_LIVE_PROJECT for a paid live run.")
    raise SystemExit(asyncio.run(run(args.mode, args.project)))


if __name__ == "__main__":
    main()
