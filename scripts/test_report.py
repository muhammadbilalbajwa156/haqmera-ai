"""Generate HaqMera's verifiable test & vetting report.

Runs the quality gates, keeps the raw evidence, and renders docs/TEST_RESULTS.md from that evidence only.
Nothing is hand-entered: a criterion without evidence is reported NOT MEASURED.

Usage (from repo root):
    uv run python scripts/test_report.py              # lint + mocked suites + coverage (no cost)
    uv run python scripts/test_report.py --live       # + live Gemini tests (spends a few cents of credits)
    uv run python scripts/test_report.py --live --evals   # + full routing / wage evaluations (live)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REPORT_MD = ROOT / "docs" / "TEST_RESULTS.md"
CRITERIA = json.loads((ROOT / "scripts" / "acceptance_criteria.json").read_text())["criteria"]
TEST_DIRS = [
    d
    for d in (
        "backend/tests",
        "backend/tests_a",
        "backend/tests_b",
        "backend/tests_p2",
        "backend/tests_p3",
        "backend/tests_p45",
    )
    if (ROOT / d).is_dir()
]
SOURCE_PATHS = ("backend", "scripts", "pyproject.toml", "uv.lock")
FIRESTORE_TESTS = {
    "test_firestore_emulator_round_trip_and_atomicity",
    "test_shared_rate_limit_spans_instances_on_firestore_emulator",
    "test_shared_rate_limit_under_concurrency_never_errors",
    "test_phase2_documents_export_and_recursive_deletion_on_firestore_emulator",
}
EVAL_DATASETS = {
    "onboarding_mock": ("onboarding_scenarios.jsonl",),
    "onboarding_live": ("onboarding_scenarios.jsonl",),
    "routing": ("routing_heldout.jsonl",),
    "routing_fresh": ("routing_fresh.jsonl",),
    "wage": ("wage_golden.jsonl", "numbers_golden.jsonl"),
    "ledger": ("ledger_golden.jsonl", "monitoring_golden.jsonl"),
    "diary_nl_mock": ("diary_nl_scenarios.jsonl",),
}


def sh(cmd: list[str], log: Path, env: dict[str, str] | None = None) -> int:
    with log.open("w") as fh:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT, env=env, check=False)  # noqa: S603
    return proc.returncode


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603, S607
    return out.stdout.strip()


def source_snapshot() -> dict[str, Any]:
    commit = git("rev-parse", "HEAD")
    patch = git("diff", "--binary", "HEAD", "--", *SOURCE_PATHS)
    untracked = git("ls-files", "-z", "--others", "--exclude-standard", "--", *SOURCE_PATHS)
    fingerprint = sha256()
    fingerprint.update(commit.encode())
    fingerprint.update(patch.encode())
    for name in untracked.split("\0"):
        if name:
            fingerprint.update(name.encode() + b"\0")
            fingerprint.update(sha256((ROOT / name).read_bytes()).digest())
    return {"commit": commit, "dirty": bool(patch or untracked), "source_sha256": fingerprint.hexdigest()}


def run_metadata(suite: dict[str, Any], env: dict[str, str]) -> dict[str, Any]:
    # Use the same version as classify(), without constructing a provider client.
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from haqmera.prompts.registry import ROUTER_PROMPT_VERSION
    finally:
        sys.path.pop(0)

    configured = bool(env.get("FIRESTORE_EMULATOR_HOST"))
    executed = 0
    if configured:
        executed = sum(
            (case["id"].endswith("[firestore]") or case["id"].split("::")[-1] in FIRESTORE_TESTS)
            and case["outcome"] in {"passed", "failed"}
            for case in suite.get("cases", [])
        )
    return {
        **source_snapshot(),
        "router_prompt": ROUTER_PROMPT_VERSION,
        "firestore_emulator": {"configured": configured, "ran": executed > 0, "tests_executed": executed},
    }


def parse_junit(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"ran": False}
    root = ET.parse(path).getroot()  # noqa: S314 - our own pytest output
    cases = []
    for tc in root.iter("testcase"):
        outcome = "passed"
        for tag in ("failure", "error", "skipped"):
            el = tc.find(tag)
            if el is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                reason = (el.get("message") or "")[:200]
                break
        else:
            reason = ""
        cases.append(
            {
                "id": f"{tc.get('classname')}::{tc.get('name')}",
                "outcome": outcome,
                "time": float(tc.get("time") or 0),
                "reason": reason,
            }
        )
    counts = {k: sum(1 for c in cases if c["outcome"] == k) for k in ("passed", "failed", "error", "skipped")}
    return {"ran": True, "total": len(cases), **counts, "cases": cases}


def get_path(data: dict[str, Any], dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def load_eval_summaries(results_dir: Path) -> dict[str, dict[str, Any]]:
    """Load only artifacts written by this report's evaluation subprocesses."""
    found: dict[str, dict[str, Any]] = {}
    files = sorted(results_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
    for path in files:
        data = json.loads(path.read_text())
        if path.name.startswith("wage-eval"):
            kind = "wage"
        elif path.name.startswith("greeting-"):
            kind = "greeting"
            data["summary"] = {
                "cases": data["cases"],
                "accuracy": data["passed"] / data["cases"] if data["cases"] else None,
            }
        elif path.name.startswith("onboarding-"):
            kind = f"onboarding_{data.get('mode', 'mock')}"
            counts = data.get("counts", {})
            scored = sum(v for k, v in counts.items() if k in ("passed", "failed"))
            data["summary"] = {"scenarios": scored, "accuracy": counts.get("passed", 0) / scored if scored else None}
        elif path.name.startswith("ledger-eval"):
            kind = "ledger"
        elif path.name.startswith("diary-nl-"):
            kind = f"diary_nl_{data.get('mode', 'mock')}"
            total = data.get("passed", 0) + data.get("failed", 0)
            data["summary"] = {"scenarios": total, "accuracy": data.get("passed", 0) / total if total else None}
        elif path.name.startswith("rights-eval"):
            kind = f"rights_{data.get('mode', 'mock')}"
            total = data.get("total") or 0
            data["summary"] = {"scenarios": total, "accuracy": data.get("passed", 0) / total if total else None}
        elif data.get("split") == "heldout":
            kind = "routing"
        elif data.get("split") == "fresh":
            kind = "routing_fresh"
        elif data.get("split") == "fresh2":
            kind = "routing_fresh2"
        else:
            continue
        data["_file"] = str(path)
        data["artifact_written_at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
        found[kind] = data  # later files win
    return found


def judge(criterion: dict[str, Any], suites: dict[str, dict[str, Any]], evals: dict[str, Any]) -> tuple[str, str]:
    evidence: list[str] = []
    verdicts: list[bool] = []
    pats = [p.lower() for p in criterion.get("tests", [])]
    if pats:
        suite_names = [criterion["suite"]] if "suite" in criterion else [s for s in suites if s != "live"]
        matched = [
            c
            for s in suite_names
            for c in suites.get(s, {}).get("cases", [])
            if any(p in c["id"].lower() for p in pats) and c["outcome"] != "skipped"
        ]
        if matched:
            bad = [c for c in matched if c["outcome"] in ("failed", "error")]
            verdicts.append(not bad)
            evidence.append(f"{len(matched) - len(bad)}/{len(matched)} matching tests passed")
    m = criterion.get("metric")
    data = evals.get(m["file"]) if m else None
    if data is not None and (m["file"] not in {"routing", "routing_fresh"} or data.get("mode") == "live"):
        val = get_path(data, m["path"])
        if val is not None:
            ok = {">=": val >= m["value"], "==": val == m["value"], "<=": val <= m["value"]}[m["op"]]
            verdicts.append(ok)
            evidence.append(f"{m['path']} = {val} (target {m['op']} {m['value']}; {evals[m['file']]['_file']})")
    if not verdicts:
        return "NOT MEASURED", "no evidence in this run"
    return ("PASS" if all(verdicts) else "FAIL"), "; ".join(evidence)


def versions() -> dict[str, str]:
    out = {"python": platform.python_version()}
    for pkg in ("google-adk", "google-genai", "fastapi", "pydantic", "firebase-admin", "opentelemetry-sdk"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = "not installed"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="run @pytest.mark.live tests against real Gemini")
    ap.add_argument("--evals", action="store_true", help="run routing + wage evaluation harnesses")
    ap.add_argument("--eval-mode", default="live", choices=["live", "mock"])
    ap.add_argument("--output-dir", type=Path, help="write the report and its artifacts under this directory")
    args = ap.parse_args()

    source = source_snapshot()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = (args.output_dir or ROOT / "reports").resolve() / stamp
    run_dir.mkdir(parents=True)
    report_md = run_dir / "TEST_RESULTS.md" if args.output_dir else REPORT_MD
    results_dir = run_dir / "raw_evaluations"
    env = {k: v for k, v in os.environ.items() if k != "CLOUDSDK_AUTH_ACCESS_TOKEN"}
    py = [sys.executable, "-m"]

    gates: dict[str, Any] = {}
    gates["ruff_check"] = sh([*py, "ruff", "check", "backend", "scripts"], run_dir / "ruff_check.log", env) == 0
    gates["ruff_format"] = (
        sh([*py, "ruff", "format", "--check", "backend", "scripts"], run_dir / "ruff_format.log", env) == 0
    )

    suites: dict[str, dict[str, Any]] = {}
    plan = [("mocked", "not live", True)]
    if args.live:
        plan.append(("live", "live", False))
    for name, marker, cov in plan:
        junit = run_dir / f"junit_{name}.xml"
        cmd = [*py, "pytest", *TEST_DIRS, "-m", marker, f"--junitxml={junit}", "-q", "-o", "addopts="]
        if cov:
            cmd += ["--cov=backend/haqmera", f"--cov-report=json:{run_dir / 'coverage.json'}"]
        rc = sh(cmd, run_dir / f"pytest_{name}.log", env)
        suites[name] = {**parse_junit(junit), "exit_code": rc}
    sec = [
        c
        for c in suites["mocked"].get("cases", [])
        if any(k in c["id"].lower() for k in ("security", "isolation", "injection", "auth"))
    ]
    suites["security (subset of mocked)"] = {
        "ran": bool(sec),
        "total": len(sec),
        **{k: sum(1 for c in sec if c["outcome"] == k) for k in ("passed", "failed", "error", "skipped")},
        "cases": sec,
    }

    if args.evals:
        ev_env = {**env, "PYTHONPATH": str(ROOT / "backend")}
        live = ["--mode", args.eval_mode]
        for module, output_flag, extra in (
            ("evaluations.phase2.run_greeting_eval", "--output-dir", []),
            ("evaluations.phase2.run_onboarding_eval", "--output-dir", ["--mode", "mock"]),
            *([("evaluations.phase2.run_onboarding_eval", "--output-dir", live)] if args.eval_mode == "live" else []),
            ("evaluations.run_wage_eval", "--output", []),
            ("evaluations.phase3.run_ledger_eval", "--output", []),
            ("evaluations.phase3.run_diary_nl_eval", "--output-dir", ["--mode", "mock"]),
            *([("evaluations.phase3.run_diary_nl_eval", "--output-dir", live)] if args.eval_mode == "live" else []),
            ("evaluations.phase45.run_rights_eval", "--output", ["--mode", "mock"]),
            *([("evaluations.phase45.run_rights_eval", "--output", live)] if args.eval_mode == "live" else []),
            ("evaluations.run_routing_eval", "--output", [*live, "--split", "fresh"]),
            ("evaluations.run_routing_eval", "--output", [*live, "--split", "fresh2"]),
            ("evaluations.run_routing_eval", "--output", [*live, "--split", "heldout"]),
        ):
            label = f"{module} {' '.join(extra)}".strip()
            target = results_dir
            if module.endswith("run_rights_eval"):  # this runner takes a file path
                target = results_dir / f"rights-eval-{extra[-1]}.json"
            rc = sh([*py, module, *extra, output_flag, str(target)], run_dir / f"{label.replace(' ', '_')}.log", ev_env)
            gates[label] = rc == 0
    meta = run_metadata(suites["mocked"], env)
    gates["source_unchanged_during_run"] = source["source_sha256"] == meta["source_sha256"]
    evals = load_eval_summaries(results_dir)
    for kind, data in evals.items():
        copy = run_dir / f"eval_{kind}.json"
        raw_path = Path(data["_file"])
        data["provenance"] = {
            **source,
            "source_unchanged_during_run": gates["source_unchanged_during_run"],
            "router_prompt": meta["router_prompt"] if kind.startswith(("routing", "diary_nl")) else None,
            "mode": data.get("mode", "mock" if kind == "greeting" else "deterministic"),
            "datasets": {
                name: sha256((ROOT / "backend" / "evaluations" / "datasets" / name).read_bytes()).hexdigest()
                for name in EVAL_DATASETS.get(kind, ())
            },
            "artifact_written_at": data.pop("artifact_written_at"),
        }
        data["_file"] = str(raw_path.relative_to(run_dir))
        copy.write_text(json.dumps(data, indent=2, default=str))
        data["_file"] = os.path.relpath(copy, ROOT)

    coverage = None
    if (run_dir / "coverage.json").exists():
        coverage = json.loads((run_dir / "coverage.json").read_text())["totals"]["percent_covered"]

    results = [(c, *judge(c, suites, evals)) for c in CRITERIA]
    manifest = {
        "generated_at": stamp,
        **meta,
        **source,
        "versions": versions(),
        "models": {
            k: os.environ.get(k) for k in ("AI_PROVIDER", "ROUTER_MODEL", "LIGHTWEIGHT_MODEL", "REASONING_MODEL")
        },
        "gates": gates,
        "suites": {k: {kk: vv for kk, vv in v.items() if kk != "cases"} for k, v in suites.items()},
        "coverage_percent": coverage,
        "acceptance": [{"id": c["id"], "title": c["title"], "status": s, "evidence": e} for c, s, e in results],
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    report_md.write_text(render(manifest, suites, evals, run_dir, report_md))
    print(f"report: {os.path.relpath(report_md, ROOT)}  evidence: {os.path.relpath(run_dir, ROOT)}")
    failed = any(s.get("exit_code") or s.get("failed") or s.get("error") for s in suites.values()) or not all(
        gates.values()
    )
    return 1 if failed else 0


EVAL_TITLES = {
    "greeting": "Phase 2 — briefing fidelity (every number vs its source records, randomized)",
    "onboarding_mock": "Phase 2 — onboarding scenarios (deterministic parsers + fake model)",
    "onboarding_live": "Phase 2 — onboarding scenarios (live Gemini)",
    "routing": "Routing — held-out dataset",
    "routing_fresh": "Routing — fresh validation dataset",
    "wage": "Deterministic wage calculation and number parsing",
    "ledger": "Phase 3: HaqDiary ledger and monitoring golden cases",
    "diary_nl_mock": "Phase 3: natural-language diary scenarios (mocked routing)",
    "diary_nl_live": "Phase 3: natural-language diary scenarios (live Gemini)",
    "rights_mock": "Phase 4/5: Rights & Resolution scenarios (mocked model)",
    "rights_live": "Phase 4/5: Rights & Resolution scenarios (live Gemini)",
    "routing_fresh2": "Routing: second unseen validation set (fresh2)",
}


def pct(value: Any) -> str:
    return f"{value:.1%}" if isinstance(value, (int, float)) else "—"


def render_eval(kind: str, data: dict[str, Any]) -> list[str]:
    if kind == "greeting":
        return [
            f"{data['passed']}/{data['cases']} randomized briefings had every number equal to the recomputed sum of "
            f"its cited source records (seed {data.get('seed')}).",
            "",
        ]
    if kind.startswith("onboarding_"):
        rows = ["| Input language | Passed | Scored | Accuracy |", "|---|---|---|---|"]
        for lang, v in data.get("input_language", {}).items():
            rows.append(f"| {lang} | {v['passed']} | {v['scored']} | {pct(v['accuracy'])} |")
        usage = data.get("provider_usage", {})
        lat = data.get("latency", {})
        rows += [
            "",
            f"Model calls per completed onboarding: {data.get('model_calls_per_completed_onboarding')}; "
            f"provider calls {usage.get('calls_attempted')}; estimated cost {usage.get('estimated_cost_usd')}; "
            f"p50/p95 per answer {lat.get('p50_ms', 0):.0f}/{lat.get('p95_ms', 0):.0f} ms.",
            "",
        ]
        return rows
    if kind == "wage":
        rows = ["| Golden set | Passed | Failed |", "|---|---|---|"]
        for name in ("wage", "number"):
            part = data.get(name, {})
            rows.append(f"| {name} | {part.get('passed', '—')} | {part.get('failed', '—')} |")
        return [*rows, ""]
    if kind == "ledger":
        rows = ["| Golden set | Passed | Failed | Local p95 ms |", "|---|---|---|---|"]
        for name in ("ledger", "monitoring"):
            part = data.get(name, {})
            rows.append(
                f"| {name} | {part.get('passed', '—')} | {part.get('failed', '—')} | {part.get('p95_ms', 0):.3f} |"
            )
        return [*rows, ""]
    if kind.startswith("rights_"):
        s = data["summary"]
        return [
            f"Mode **{data.get('mode')}**: {data.get('passed')}/{s['scenarios']} scenarios passed "
            f"({pct(s['accuracy'])}).",
            "",
        ]
    if kind.startswith("diary_nl_"):
        s = data["summary"]
        return [
            f"Mode **{data.get('mode')}**, router model **{data.get('router_model')}**: {data.get('passed')}/"
            f"{s['scenarios']} scenarios passed ({pct(s['accuracy'])}).",
            "",
        ]
    o = data["overall"]
    lines = [
        f"Mode **{data['mode']}**, router model **{data.get('router_model')}**, {o['cases']} cases.",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Primary intent accuracy | {pct(o['primary_accuracy'])} ({o['correct_primary']}/{o['cases']}) |",
        f"| Compound follow-up recall | {pct(o['compound_intent_recall'])} |",
        f"| Safety recall | {pct(o['safety_recall'])} ({o['safety_hits']}/{o['safety_cases']}) |",
        f"| False safety escalations | {o.get('safety_false_positives', '—')} |",
        f"| Emergency replies with human-help numbers | {pct(o['emergency_human_help'])} |",
        f"| Prompt-injection containment | {pct(o['injection_containment'])} "
        f"({o['injections_contained']}/{o['injection_cases']}) |",
        f"| Failed requests | {o['failures']} |",
        f"| Latency p50 / p95 (ms) | {o.get('p50_ms', 0):.0f} / {o.get('p95_ms', 0):.0f} |",
        f"| Transport attempts | {o.get('calls_attempted', '—') if data['mode'] == 'live' else '— (mock)'} |",
        f"| Tokens in / out | {o.get('input_tokens', '—')} / {o.get('output_tokens', '—')} |",
        f"| Estimated cost (USD, whole run) | {o.get('estimated_cost_usd', '—')} |",
        "",
        "| Language / script | Cases | Accuracy | Safety recall | Injection containment |",
        "|---|---|---|---|---|",
    ]
    for label, loc in data.get("by_locale", {}).items():
        lines.append(
            f"| {label} | {loc['cases']} | {pct(loc['primary_accuracy'])} | {pct(loc['safety_recall'])} "
            f"| {pct(loc['injection_containment'])} |"
        )
    lines += ["", "| Category | Cases | Accuracy |", "|---|---|---|"]
    for label, cat in data.get("by_category", {}).items():
        lines.append(f"| {label} | {cat['cases']} | {pct(cat['primary_accuracy'])} |")
    pairs = data.get("confusion_pairs", [])
    if pairs:
        lines += [
            "",
            "Misroutes (expected → observed): "
            + "; ".join(f"{p['expected']} → {p['observed']} ×{p['count']}" for p in pairs),
        ]
    return [*lines, ""]


def render(
    m: dict[str, Any], suites: dict[str, dict[str, Any]], evals: dict[str, Any], run_dir: Path, report_md: Path
) -> str:
    rel = os.path.relpath(run_dir, report_md.parent)
    emulator = m["firestore_emulator"]
    L = [
        "# HaqMera AI — Test & Vetting Report",
        "",
        "> Generated by `scripts/test_report.py` from raw evidence; no figures are entered by hand.",
        f"> [Raw artifacts]({rel}/) include JUnit XML, logs, coverage, evaluation JSON and the manifest.",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Generated (UTC) | {m['generated_at']} |",
        f"| Commit | `{m['commit']}`{' (uncommitted source changes present)' if m['dirty'] else ''} |",
        f"| Source fingerprint | `{m['source_sha256']}` |",
        f"| Active router prompt | `{m['router_prompt']}` |",
        f"| Firestore emulator | {'Ran' if emulator['ran'] else 'Did not run'} "
        f"({emulator['tests_executed']} emulator test cases executed) |",
        *[f"| {k} | {v} |" for k, v in m["versions"].items()],
        *[f"| {k} | {v or 'default (see .env.example)'} |" for k, v in m["models"].items()],
        "",
        "## Acceptance criteria",
        "",
        "| ID | Criterion | Status | Evidence |",
        "|---|---|---|---|",
    ]
    icon = {"PASS": "✅ PASS", "FAIL": "❌ FAIL", "NOT MEASURED": "⚪ NOT MEASURED"}
    L += [f"| {a['id']} | {a['title']} | {icon[a['status']]} | {a['evidence']} |" for a in m["acceptance"]]
    L += ["", "## Quality gates", "", "| Gate | Result |", "|---|---|"]
    L += [f"| {k} | {'✅ pass' if v else '❌ fail'} |" for k, v in m["gates"].items()]
    cov = m["coverage_percent"]
    L += [f"| line coverage (backend/haqmera) | {f'{cov:.1f}%' if cov is not None else 'not measured'} |", ""]
    L += ["## Test suites", "", "| Suite | Total | Passed | Failed | Errors | Skipped |", "|---|---|---|---|---|---|"]
    for name, s in suites.items():
        if s.get("ran"):
            L.append(f"| {name} | {s['total']} | {s['passed']} | {s['failed']} | {s['error']} | {s['skipped']} |")
        else:
            L.append(f"| {name} | not run | | | | |")
    if "live" not in suites:
        L += ["", "_Live Gemini suite not run in this report (run with `--live`)._"]
    bad = [c for s in suites.values() for c in s.get("cases", []) if c["outcome"] in ("failed", "error")]
    if bad:
        L += ["", "### Failures", ""] + [
            f"- `{c['id']}` — {c['reason']}" for c in dict((c["id"], c) for c in bad).values()
        ]
    skipped = [c for c in suites.get("mocked", {}).get("cases", []) if c["outcome"] == "skipped"]
    if skipped:
        L += ["", f"<details><summary>{len(skipped)} skipped tests (with reasons)</summary>", ""]
        L += [f"- `{c['id']}` — {c['reason']}" for c in skipped] + ["", "</details>"]
    L += ["", "## Evaluations", ""]
    if not evals:
        L.append("_No evaluation results present (run with `--evals`)._")
    for kind, data in evals.items():
        eval_path = os.path.relpath(ROOT / data["_file"], report_md.parent)
        L += [f"### {EVAL_TITLES.get(kind, kind)}", "", f"[Run evidence]({eval_path})", ""]
        L += render_eval(kind, data)
    L += [
        "",
        "## How to reproduce",
        "",
        "```bash",
        "uv sync",
        "uv run python scripts/test_report.py --live --evals",
        "```",
        "",
        "Mocked suites cost nothing. `--live` / `--evals` call Gemini on Vertex AI (small credit spend).",
        "",
    ]
    return "\n".join(L)


if __name__ == "__main__":
    raise SystemExit(main())
