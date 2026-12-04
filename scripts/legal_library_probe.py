"""Probe the mounted FastAPI route against Google with fixed, public legal questions."""

import argparse
import asyncio
import json
from decimal import Decimal
from time import perf_counter

import httpx
from legal_library_ingest import documents_url, inventory
from legal_library_provision import Cloud, CloudError

from evaluations.phase6.mock import build_app
from haqmera.api.legal_library import router
from haqmera.legal.library.config import SEARCH_COST_USD, LegalLibrarySettings
from haqmera.legal.library.corpus import load_corpus
from haqmera.legal.library.service import LegalLibrary
from haqmera.legal.library.sources import DOCUMENTS

QUESTIONS = (
    ("ur", "پنجاب میں ۲۰۲۵ کی کم از کم اجرت کتنی تھی؟"),
    ("ur-roman", "Ujrat ki muddat kitni ho sakti hai?"),
    ("pa", "مزدوری وچ کٹوتی کیہڑی ہو سکدی اے؟"),
    ("en", "How is overtime calculated under the Punjab Labour Code?"),
    ("ur", "اگر تنخواہ دیر سے ملے تو اجرت میں تاخیر پر کیا کارروائی ہے؟"),
    ("ur-roman", "Naukri khatam hone par final pay kab milegi?"),
    ("pa", "پنجاب وچ گھٹ توں گھٹ دیہاڑی کنی اے؟"),
    ("en", "Payment of Wages Act section 10 deductions for damage or loss"),
)


def check_ready(settings: LegalLibrarySettings, required: set[str]) -> None:
    with httpx.Client(timeout=25) as client:
        entries = inventory(Cloud(client, settings), documents_url(settings), "documents")
    ready = {d["id"] for d in entries if d.get("indexStatus", {}).get("indexTime")}
    if not required <= ready or len(entries) != len(DOCUMENTS):
        raise SystemExit(f"Expected indexed documents {sorted(required)}. Ready: {sorted(ready)}")


async def probe(settings: LegalLibrarySettings) -> None:
    load_corpus()
    test_app = build_app()
    test_app.app.include_router(router, prefix="/api/v1")
    test_app.app.state.legal_library = LegalLibrary(settings)
    total = Decimal(0)
    async with test_app.client() as client:
        for locale, question in QUESTIONS:
            start = perf_counter()
            response = await client.post("/api/v1/rights/library/search", json={"query": question, "language": locale})
            latency_ms = round((perf_counter() - start) * 1000, 1)
            response.raise_for_status()
            result = response.json()["data"]
            total += Decimal(result["estimated_search_usd"])
            print(json.dumps({"query": question, "latency_ms": latency_ms, **result}, ensure_ascii=False), flush=True)
    print(f"{len(QUESTIONS)} route probes. Estimated list-price search spend: USD {total}.", flush=True)


def provider_features(settings: LegalLibrarySettings) -> None:
    with httpx.Client(timeout=20) as client:
        cloud = Cloud(client, settings)
        for language, query in (
            ("ur-PK", "اجرت کی مدت کتنی ہو سکتی ہے؟"),
            ("ur-Latn-PK", "Ujrat ki muddat kitni ho sakti hai?"),
            ("pa-Arab-PK", "مزدوری دی مدت کنی ہو سکدی اے؟"),
        ):
            payload = {"query": query, "languageCode": language, "pageSize": 3}
            payload["contentSearchSpec"] = {"searchResultMode": "CHUNKS"}
            start = perf_counter()
            try:
                result = cloud.request("POST", settings.search_url, json=payload)
                chunks = [item.get("chunk", {}) for item in result.get("results", [])]
                output = [{"name": item.get("name"), "content": item.get("content", "")[:250]} for item in chunks]
            except CloudError as exc:
                output = {"error_status": exc.status}
            print(
                json.dumps(
                    {"locale": language, "latency_ms": round((perf_counter() - start) * 1000, 1), "chunks": output},
                    ensure_ascii=False,
                ),
                flush=True,
            )
        start = perf_counter()
        try:
            result = cloud.request(
                "POST",
                settings.search_url,
                json={
                    "query": "fixation of wage periods maximum one month",
                    "pageSize": 3,
                    "contentSearchSpec": {
                        "extractiveContentSpec": {"maxExtractiveAnswerCount": 1, "maxExtractiveSegmentCount": 1}
                    },
                },
            )
            extracts = [
                [
                    (key, len(value))
                    for key, value in result["document"].get("derivedStructData", {}).items()
                    if key in {"extractive_answers", "extractive_segments"}
                ]
                for result in result.get("results", [])
            ]
            output = {"extract_counts": extracts}
        except CloudError as exc:
            output = {"error_status": exc.status}
        print(
            json.dumps({"feature": "extractive", "latency_ms": round((perf_counter() - start) * 1000, 1), **output}),
            flush=True,
        )
        start = perf_counter()
        try:
            result = cloud.request(
                "POST",
                settings.search_url.removesuffix(":search") + ":answer",
                json={
                    "query": {"text": "What is the maximum wage period under the Payment of Wages Act?"},
                    "answerGenerationSpec": {"includeCitations": True, "answerLanguageCode": "en"},
                },
            )
            answer = result.get("answer", {})
            output = {
                "state": answer.get("state"),
                "answer": answer.get("answerText"),
                "citations": len(answer.get("citations", [])),
                "references": len(answer.get("references", [])),
            }
        except CloudError as exc:
            output = {"error_status": exc.status}
        print(
            json.dumps({"feature": "answer", "latency_ms": round((perf_counter() - start) * 1000, 1), **output}),
            flush=True,
        )
    print(f"Five additional provider probes. Budget USD {5 * SEARCH_COST_USD} at Enterprise list price.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider-features-only", action="store_true", help="run five raw provider feature probes")
    args = parser.parse_args()
    settings = LegalLibrarySettings(enabled=True, timeout_seconds=10)
    check_ready(settings, {"pb-payment-wages"} if args.provider_features_only else set(DOCUMENTS))
    if args.provider_features_only:
        provider_features(settings)
    else:
        asyncio.run(probe(settings))


if __name__ == "__main__":
    main()
