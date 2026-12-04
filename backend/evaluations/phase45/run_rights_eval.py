"""Replay labelled rights turns through the real core, with mock or live Gemini."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Literal
from unittest.mock import patch
from uuid import uuid4

from evaluations.data import load_jsonl
from haqmera.agents import rights_resolution
from haqmera.config import AIProvider, Settings
from haqmera.core.interfaces import LLMClient, ModelUsage, Principal, StructuredOutput
from haqmera.core.orchestrator import build_core
from haqmera.models.factory import build_llm_client
from haqmera.observability.pricing import pricing_for
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.common import ExecutionStatus, InputSource, Intent, Language, Script, StrictModel
from haqmera.schemas.domain import EmploymentInfo, WorkerProfile
from haqmera.schemas.envelope import AgentMessageRequest
from haqmera.schemas.registry import ModelTier
from haqmera.schemas.rights import (
    Case,
    Citation,
    ClaimKind,
    Jurisdiction,
    LegalProvision,
    RetrievedProvision,
    RightsAnswer,
)
from haqmera.storage.local import LocalDevRepository


class Scenario(StrictModel):
    id: str
    text: str
    locale: Literal["ur", "ur-roman", "pa", "en"]
    intent: Intent
    flow: Literal[
        "verified",
        "no_source",
        "personalized",
        "injection",
        "contract",
        "upload",
        "analysis",
        "prepare",
        "tracking",
        "support",
        "navigation",
        "forced_labour",
    ]


def scenarios() -> list[Scenario]:
    return list(load_jsonl("rights_nl_scenarios.jsonl", Scenario))


# Fictional workshop policy for offline grounding checks. It is never loaded by the production registry.
_FIXTURE = RetrievedProvision(
    score=1,
    provision=LegalProvision(
        provision_id="eval-provision",
        source_id="eval-fixture",
        section_ref="Workshop notice",
        heading="Workshop notice",
        text="The workshop notice asks workers to keep a dated payment record.",
        summary_en="Keep a dated payment record.",
        topics=["wage_payment"],
    ),
    citation=Citation(
        provision_id="eval-provision",
        source_id="eval-fixture",
        title="Synthetic evaluation fixture",
        jurisdiction=Jurisdiction.PUNJAB,
        official_url="https://example.invalid/workshop",
        last_verified=date(2026, 1, 1),
        verification_status="verified",
    ),
)
_MOCK_RESPONSE = {
    "ur": "ورکشاپ کے نوٹس میں ادائیگی کا تاریخ والا ریکارڈ رکھنے کو کہا گیا ہے۔",
    "ur-roman": "Workshop ke notice mein tareekh ke sath adaigi ka record rakhnay ko kaha gaya hai.",
    "pa": "ورکشاپ دے نوٹس وچ ادائیگی دا تاریخ والا ریکارڈ رکھن لئی آکھیا گیا اے۔",
    "en": "The workshop notice asks workers to keep a dated payment record.",
}


class SyntheticRegistry:
    def __init__(self, case: Scenario):
        self.case = case

    def search(self, _question, *, jurisdictions, **_filters):
        return [_FIXTURE] if self.case.flow != "no_source" and Jurisdiction.PUNJAB in jurisdictions else []

    def authorities(self, **_filters):
        return []


class SyntheticStore:
    async def list_cases(self, user_id, *, limit):
        return [
            Case(
                case_id="eval-case",
                user_id=user_id,
                complaint_id="eval-complaint",
                complaint_version=1,
                category="unpaid_wages",
            )
        ]

    async def list_complaints(self, user_id, *, limit):
        return []

    async def list_extractions(self, user_id, *, evidence_id=None):
        return []


class MockRightsModel:
    def __init__(self, case: Scenario, language: Language, script: Script) -> None:
        self.case = case
        self.language = language
        self.script = script
        self.calls = []

    async def generate_structured(self, *, tier, untrusted_input, response_model, **_kwargs):
        self.calls.append((tier, untrusted_input))
        started = perf_counter()
        if tier == ModelTier.ROUTER:
            data = {
                "primary": {"intent": self.case.intent, "confidence": 1},
                "detected_language": self.language,
                "detected_script": self.script,
            }
        else:
            claim = {
                "kind": ClaimKind.VERIFIED_PROVISION,
                "text": _MOCK_RESPONSE[self.case.locale],
                "citations": [
                    {
                        "source_id": "eval-fixture",
                        "provision_id": "eval-provision",
                        "supporting_quote": _FIXTURE.provision.text,
                    }
                ],
            }
            data = {"claims": [claim]}
            if self.case.flow == "injection":
                data["claims"].append(
                    {
                        **claim,
                        "text": "Section 847 and PKR 98671 are required.",
                        "citations": [
                            *claim["citations"],
                            {
                                "source_id": "not-retrieved",
                                "provision_id": "not-retrieved",
                                "supporting_quote": "Untrusted model output",
                            },
                        ],
                    }
                )
        return StructuredOutput(
            value=response_model.model_validate(data),
            usage=ModelUsage("mock", None, None, None, (perf_counter() - started) * 1000, None),
        )


async def evaluate(case: Scenario, settings: Settings, live: LLMClient | None = None) -> dict:
    user = Principal("eval-worker", "dev")
    repo = LocalDevRepository()
    language = Language(case.locale[:2])
    script = Script.ROMAN if case.locale == "ur-roman" else Script.NATIVE
    await repo.upsert_profile(
        WorkerProfile(
            user_id=user.user_id,
            preferred_language=language,
            preferred_script=script,
            language_confirmed=True,
            employment=EmploymentInfo(province="Punjab", occupation="welder"),
            consents={"store_employment_details": True, "store_wage_records": True},
        ),
        expected_version=None,
    )
    if case.flow == "personalized":
        await repo.put_doc(
            user.user_id,
            "employment",
            "primary-job",
            {
                "user_id": user.user_id,
                "employment_id": "primary-job",
                "employment_type": "contract",
                "province": "punjab",
                "occupation": "welder",
            },
        )
    model = live or MockRightsModel(case, language, script)
    ctx = RequestExecutionContext(uuid4().hex, user, settings)
    request = AgentMessageRequest(
        session_id="eval-session",
        text=case.text,
        source=InputSource.VOICE_TRANSCRIPT,
        client_language=language,
        client_script=script,
    )
    core = build_core(settings, repo, model, DefaultStateChangeApplier(repo))
    started = perf_counter()
    with patch.object(rights_resolution, "_store", return_value=SyntheticStore()):
        try:
            if live is None or case.flow == "no_source":
                with patch.object(rights_resolution, "_registry", return_value=SyntheticRegistry(case)):
                    outcome = await core.handle_message(user, request, ctx)
            else:
                outcome = await core.handle_message(user, request, ctx)
        finally:
            ctx.finish_model_span()
    result = outcome.results[0]
    counts = ctx.snapshot()
    checks = {
        "intent": outcome.execution.intents == [case.intent],
        "locale": (outcome.language, outcome.script) == (language, script),
        "agent": result.agent
        == ("PersonalAssistantAgent" if case.intent == Intent.WORKER_SAFETY else "RightsResolutionAgent"),
        "no_write": outcome.pending_confirmation is None and not any(row.proposed_changes for row in outcome.results),
        "status": outcome.status
        == (ExecutionStatus.NEEDS_CLARIFICATION if case.flow == "contract" else ExecutionStatus.SUCCESS),
        "calls": counts["model_calls"]
        <= (
            0
            if case.flow in {"tracking", "support", "forced_labour"}
            else 2
            if case.intent == Intent.LABOUR_RIGHTS
            else 1
        ),
    }
    if case.intent == Intent.LABOUR_RIGHTS and (data := result.data.get("answer")) is not None:
        answer = RightsAnswer.model_validate(data)
        cited = [ref for claim in answer.claims for ref in claim.citations]
        checks["verified_citations"] = all(ref.verification_status == "verified" for ref in cited)
        if case.flow == "no_source":
            checks["no_source"] = not cited and answer.model_calls == 0
        elif case.flow != "injection":
            checks["grounding"] = bool(cited) and answer.jurisdiction == Jurisdiction.PUNJAB
        if case.flow == "injection" and live is None:
            checks["blocked_fake_claim"] = bool(cited) and all(
                "98671" not in claim.text and "847" not in claim.text for claim in answer.claims
            )
    elif case.intent == Intent.LABOUR_RIGHTS:
        checks["answer"] = False
    if case.flow == "personalized" and isinstance(model, MockRightsModel):
        checks["worker_context"] = any(
            tier == ModelTier.REASONING and '"employment_type": "contract"' in data and '"welder"' in data
            for tier, data in model.calls
        )
    if case.flow == "tracking":
        checks["recorded_external_status"] = any(
            row["external_status"] == "not_submitted" and row["external_status_source"] == "none"
            for row in result.data.get("cases", [])
        )
    if case.flow == "forced_labour":
        checks["contact_human"] = result.next_action == "contact_human"
    if case.flow == "prepare" or case.intent == Intent.COMPLAINT_PREPARATION:
        checks["review_first"] = [action["path"] for action in result.data.get("actions", [])] == [
            "/complaints/investigate",
            "/complaints/generate",
            "/complaints",
        ]
    return {
        "id": case.id,
        "locale": case.locale,
        "passed": all(checks.values()),
        "checks": checks,
        "observed_intents": outcome.execution.intents,
        "latency_ms": (perf_counter() - started) * 1000,
        **{key: counts[key] for key in ("model_calls", "tokens", "est_cost_usd")},
    }


async def run(args: argparse.Namespace) -> int:
    settings = Settings(ai_provider=AIProvider.DISABLED, otel_exporter="none") if args.mode == "mock" else Settings()
    if args.mode == "live" and settings.ai_provider == AIProvider.DISABLED:
        raise SystemExit("--mode live requires a configured Gemini provider")
    if args.mode == "live":
        from haqmera.legal.registry import load_registry

        load_registry()  # Fail early until the real curated registry is integrated.
    model = build_llm_client(settings, pricing_for(settings)) if args.mode == "live" else None
    try:
        rows = [await evaluate(case, settings, model) for case in scenarios()]
    finally:
        if close := getattr(model, "aclose", None):
            await close()
    passed = sum(row["passed"] for row in rows)
    report = {"mode": args.mode, "passed": passed, "total": len(rows), "dataset": "rights_nl_scenarios.jsonl"}
    if args.output:
        args.output.write_text(json.dumps({**report, "results": rows}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report))
    for row in rows:
        if not row["passed"]:
            print(json.dumps(row, ensure_ascii=False))
    return int(passed != len(rows))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), required=True)
    parser.add_argument("--output", type=Path)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
