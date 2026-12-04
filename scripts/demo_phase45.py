"""Run the synthetic Phase 4/5 worker demo against the real in-process HTTP app."""

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from collections.abc import Callable
from contextlib import contextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from google.genai import types  # noqa: E402

from haqmera.config import Settings  # noqa: E402
from haqmera.main import create_app  # noqa: E402
from haqmera.security.dev_tokens import mint_token  # noqa: E402
from haqmera.storage.objects import LocalObjectStore  # noqa: E402

DAY = "2026-11-27"
QUESTION = "پنجاب میں میری طے شدہ اجرت پوری نہیں ملی، میں کیا کر سکتا ہوں؟"
REFERENCE = "DEMO-REF-001"
SECRET = token_urlsafe(32)
OUT = ROOT / "docs/report_samples/phase45/demo"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def receipt_png() -> bytes:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        # A complete 1×1 RGB PNG for exercising the binary upload path without Pillow.
        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        return (
            PNG_SIGNATURE
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff"))
            + chunk(b"IEND", b"")
        )

    image = Image.new("RGB", (490, 224), "white")
    canvas = ImageDraw.Draw(image)
    canvas.rectangle((22, 20, 468, 204), outline="#333333", width=2)
    canvas.multiline_text(
        (40, 41),
        f"SYNTHETIC SALARY RECEIPT\n\nDemo workshop\nPayment date: {DAY}\nAmount paid: PKR 800.00",
        fill="#111111",
        spacing=8,
    )
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class RecordedGemini:
    """RECORDED FAKE at the Gemini SDK transport boundary. No live response or token measurements."""

    def __init__(self, receipt: bytes) -> None:
        self.receipt = receipt
        self.calls: list[str] = []
        self.aio = SimpleNamespace(models=self, aclose=self.aclose)

    async def aclose(self) -> None:
        pass

    def close(self) -> None:
        pass

    async def generate_content(self, *, model, contents, config):
        assert config.response_mime_type == "application/json"
        schema = config.response_json_schema["title"]
        self.calls.append(schema)
        if schema == "DocumentCandidate":
            assert contents[1].inline_data.mime_type == "image/png"
            assert contents[1].inline_data.data == self.receipt
            payload = {
                "fields": [
                    {"name": name, "value": value, "confidence": "high", "readable": True}
                    for name, value in (
                        ("document_type", "salary_receipt"),
                        ("payment_amount", "800.00"),
                        ("payment_date", DAY),
                    )
                ]
            }
        elif schema == "CandidateAnswer":
            # Exercise the real deterministic fallback if the registry gains wage coverage.
            payload = {
                "claims": [
                    {
                        "kind": "verified_provision",
                        "text": "اپنی اجرت اور ادائیگی کا ریکارڈ سنبھالیں۔",
                        "citations": [
                            {
                                "source_id": "unsupported-test-fixture",
                                "provision_id": "unsupported-test-fixture",
                                "supporting_quote": "Synthetic output for application validation.",
                            }
                        ],
                    }
                ]
            }
        else:
            raise AssertionError(f"Unexpected Gemini request for {schema}")
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text=json.dumps(payload))]))]
        )


@contextmanager
def demo_client(backend: str, directory: Path):
    if backend == "firestore":
        if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
            raise ValueError("Set FIRESTORE_EMULATOR_HOST (e.g. 127.0.0.1:8110) to run the demo on the emulator.")
        # Storage always uses the pinned demo-* emulator project below, whatever GOOGLE_CLOUD_PROJECT says.
    settings = Settings(
        _env_file=None,
        environment="test",
        storage_backend=backend,
        auth_mode="dev",
        dev_auth_secret=SECRET,
        ai_provider="vertex",
        google_cloud_project="demo-haqmera",
        evidence_bucket=None,
        otel_exporter="none",
        rate_limit_per_minute=180,
    )
    app = create_app(settings)
    app.state.services.objects = LocalObjectStore(directory / "objects")
    recorded = RecordedGemini(receipt_png())
    with patch("haqmera.models.factory.build_sdk_client", return_value=recorded), TestClient(app) as client:
        yield client, recorded


def run_demo(client: TestClient, recorded: RecordedGemini, emit: Callable[[str], None] = lambda _: None) -> bytes:
    """Exercise the owner's 14 steps using bearer-authenticated HTTP for all state and lookups."""
    uid = f"phase45-demo-{uuid4().hex}"
    owner = {"Authorization": f"Bearer {mint_token(uid, SECRET)}"}
    other = {"Authorization": f"Bearer {mint_token(uid + '-other', SECRET)}"}
    statuses = []
    calls_at_step_start = 0

    def request(method, path, expected=200, *, headers=owner, key=None, **kwargs):
        headers = {**headers, **({"Idempotency-Key": key} if key else {})}
        response = client.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        allowed = expected if isinstance(expected, tuple) else (expected,)
        assert response.status_code in allowed, (method, path, response.status_code, response.text[:600])
        statuses.append(response.status_code)
        if response.headers.get("content-type", "").startswith("application/json"):
            body = response.json()
            return body["data"] if response.is_success else body["error"]
        return response

    def step(number, label, details, calls=0):
        nonlocal calls_at_step_start
        delta = len(recorded.calls) - calls_at_step_start
        assert delta == calls, (number, recorded.calls[calls_at_step_start:])
        codes = ", ".join(str(code) for code in dict.fromkeys(statuses))
        emit(f"{number:02d} {label} | HTTP {codes} | {details} | model calls {delta}")
        statuses.clear()
        calls_at_step_start = len(recorded.calls)

    def denied(method, path, **kwargs):
        request(method, path, (403, 404), headers=other, **kwargs)

    consents = {"store_profile_details": True, "store_employment_details": True, "store_wage_records": True}
    for bearer in (owner, other):
        request("PATCH", "/profile/consents", headers=bearer, json={"consents": consents})
    job = request(
        "POST",
        "/employment",
        201,
        json={
            "province": "punjab",
            "occupation": "workshop helper",
            "employment_type": "daily_wage",
            "employer_name": "نمونہ ورکشاپ",
            "start_date": DAY,
            "wage_amount_pkr": "1200",
            "wage_period": "daily",
            "payment_schedule": "daily",
            "hours_per_day": "8",
        },
    )["employment_id"]
    period = {"start": DAY, "end": DAY, "employment_id": job}
    attendance = request(
        "POST",
        "/diary/records",
        201,
        key="demo-attendance",
        json={"employment_id": job, "kind": "work_day", "work_date": DAY, "hours_worked": "8"},
    )
    request(
        "POST",
        "/wages",
        key="demo-wage",
        json={"work_date": DAY, "amount_received_pkr": "800", "hours_worked": "8"},
    )
    session = request("POST", "/sessions", 201)["session_id"]
    assert not recorded.calls
    statuses.clear()

    # 1–2. Ask in native Urdu and check the returned citations through the real registry API.
    question = {"session_id": session, "text": QUESTION, "client_language": "ur", "client_script": "native"}
    asked = request("POST", "/rights/ask", json=question)
    denied("GET", f"/sessions/{session}")
    denied("POST", "/rights/ask", json=question)
    answer = next(result["data"]["answer"] for result in asked["results"] if "answer" in result["data"])
    assert asked["language"] == answer["language"] == "ur" and asked["script"] == "native"
    assert answer["jurisdiction"] == "punjab" and answer["disclaimer"]
    assert asked["execution"]["model_calls"] == answer["model_calls"] == len(recorded.calls) <= 1
    step(1, "Ask about unpaid wages", "native Urdu", calls=answer["model_calls"])

    results = request("GET", "/rights", params={"q": QUESTION, "jurisdiction": "punjab"})
    verified = {item["provision"]["provision_id"]: item["citation"] for item in results["items"]}
    citations = [citation for claim in answer["claims"] for citation in claim["citations"]]
    assert all(
        citation["verification_status"] == "verified" and verified[citation["provision_id"]] == citation
        for citation in citations
    )
    if not citations:
        assert not results["items"]
        assert any("کوئی تصدیق شدہ قانونی ذریعہ نہیں ملا" in claim["text"] for claim in answer["claims"])
    step(
        2, "Verify legal grounding", f"{len(citations)} verified citations" if citations else "no verified source found"
    )

    # 3. Compare agreed pay with wage and diary records.
    employment = request("GET", "/employment")
    terms = request("GET", f"/employment/{job}/terms")
    summary = request("GET", "/wages/summary", params={"start": DAY, "end": DAY})
    ledger = request("GET", "/wages/analysis", params=period)["totals"]
    review = request("GET", "/rights/check", params=period)
    assert employment[0]["employment_id"] == review["employment_id"] == job
    assert Decimal(terms[0]["rate_pkr"]) == 1200
    denied("GET", f"/employment/{job}/terms")
    assert Decimal(summary["total_received_pkr"]) == Decimal(ledger["received_pkr"]) == 800
    assert ledger["status"] == "complete" and Decimal(ledger["expected_pkr"]) == 1200
    assert any(
        concern["basis"] == "contractual" and Decimal(concern["amount_pkr"]) == 400
        for concern in review["concerns"]
        if concern["amount_pkr"] is not None
    )
    for concern in review["concerns"]:
        if concern["basis"] == "legal_requirement":
            assert concern["citations"]
            assert all(citation["verification_status"] == "verified" for citation in concern["citations"])
    for path in ("/employment", "/wages", "/diary/records"):
        assert request("GET", path, headers=other) == []
    for path in ("/wages/analysis", "/rights/check"):
        denied("GET", path, params=period)
    denied("GET", f"/diary/records/{attendance['record_id']}")
    step(3, "Review employment and wages", "PKR 1,200 agreed · PKR 800 recorded")

    # 4–6. Upload private evidence, analyse once and explicitly review each proposed field.
    receipt = request(
        "POST",
        "/evidence/upload",
        201,
        key="demo-receipt",
        data={"category": "salary_receipt"},
        files={"file": ("receipt.png", recorded.receipt, "image/png")},
    )
    evidence_id = receipt["evidence_id"]
    evidence_path = f"/evidence/{evidence_id}"
    assert receipt["scan_status"] == "not_scanned" and receipt["size_bytes"] == len(recorded.receipt)
    url = request("GET", f"{evidence_path}/url")["url"]
    assert url.startswith("/api/v1/")
    assert request("GET", url.removeprefix("/api/v1")).content == recorded.receipt
    for path in (evidence_path, f"{evidence_path}/url", url.removeprefix("/api/v1")):
        denied("GET", path)
    denied("DELETE", evidence_path)
    assert request("GET", "/evidence", headers=other)["items"] == []
    linked = request(
        "PATCH",
        f"/diary/records/{attendance['record_id']}",
        json={"base_version": attendance["version"], "evidence_ids": [evidence_id]},
    )
    assert linked["evidence_ids"] == [evidence_id]
    assert request("GET", evidence_path)["linked_record_ids"] == [attendance["record_id"]]
    step(4, "Upload salary receipt", "private PNG · not scanned")

    analysis_input = {"evidence_id": evidence_id}
    extraction = request("POST", "/evidence/analyse", 201, json=analysis_input)
    denied("POST", "/evidence/analyse", json=analysis_input)
    assert extraction["model_calls"] == 1 and recorded.calls[-1] == "DocumentCandidate"
    assert extraction["model"]
    assert extraction["status"] == "proposed" and all(field["review"] == "proposed" for field in extraction["fields"])
    step(5, "Analyse receipt", f"{len(extraction['fields'])} proposed fields", calls=1)

    extraction_path = f"/evidence/extractions/{extraction['extraction_id']}"
    denied("GET", extraction_path)
    assert request("GET", extraction_path) == extraction
    extraction_path += "/review"
    decisions = {"fields": [{"field_index": i, "decision": "confirmed"} for i in range(len(extraction["fields"]))]}
    denied("POST", extraction_path, json=decisions)
    reviewed = request("POST", extraction_path, json=decisions)
    assert reviewed["status"] == "reviewed" and all(field["review"] == "confirmed" for field in reviewed["fields"])
    step(6, "Confirm extraction fields", f"{len(reviewed['fields'])} worker-confirmed fields")

    # 7–8. Build the investigation and reconcile its numbers with the deterministic ledger.
    investigate = {
        **period,
        "issue": "unpaid_wages",
        "evidence_ids": [evidence_id],
        "user_account": "مجھے طے شدہ اجرت سے کم ادائیگی ملی۔",
    }
    investigation = request("POST", "/complaints/investigate", 201, json=investigate)
    denied("POST", "/complaints/investigate", json=investigate)
    assert investigation["model_calls"] == 0 and investigation["issue"] == "unpaid_wages"
    step(7, "Investigate the period", "saved unpaid wages investigation")

    outstanding = Decimal(investigation["outstanding_pkr"])
    fresh_ledger = request("GET", "/wages/analysis", params=period)["totals"]
    assert outstanding == Decimal(ledger["outstanding_pkr"]) == Decimal(fresh_ledger["outstanding_pkr"]) == 400
    assert investigation["evidence_ids"] == [evidence_id]
    assert any(
        fact["key"] == "payment_amount"
        and Decimal(fact["value"]) == 800
        and fact["provenance"] == "document_extracted"
        and evidence_id in fact["evidence_ids"]
        for fact in investigation["confirmed"]
    )
    step(8, "Check discrepancy and evidence", f"PKR {outstanding:.2f} outstanding · 1 receipt")

    # 9–11. Generate, edit, approve the current digest, and download the real Urdu PDF.
    generate = {
        "investigation_id": investigation["investigation_id"],
        "language": "ur",
        "overrides": {"worker_name": "نمونہ کارکن", "employer_name": "نمونہ ورکشاپ"},
    }
    denied("POST", "/complaints/generate", key="demo-complaint", json=generate)
    draft = request("POST", "/complaints/generate", 201, key="demo-complaint", json=generate)
    complaint_path = f"/complaints/{draft['complaint_id']}"
    assert draft["status"] == "awaiting_review" and draft["approval"] is None and draft["official_reference"] is None
    assert request("GET", "/cases") == []
    assert request("GET", "/complaints", headers=other) == []
    denied("GET", complaint_path)
    step(9, "Generate complaint", "Urdu draft v1 · awaiting review")

    edit = {"base_lock": draft["version_lock"], "patch": {"requested_resolution": "میری باقی اجرت ادا کی جائے۔"}}
    denied("PATCH", complaint_path, json=edit)
    corrected = request("PATCH", complaint_path, json=edit)
    stale, current = corrected["versions"]
    assert stale["content_sha256"] != current["content_sha256"]

    def approval(version):
        return {"version": version["version"], "content_sha256": version["content_sha256"]}

    approval_path = f"{complaint_path}/approve"
    assert request("POST", approval_path, 409, json=approval(stale))["code"] == "CONFLICT"
    assert (
        request("POST", approval_path, 409, json={**approval(stale), "version": current["version"]})["code"]
        == "CONFLICT"
    )
    denied("POST", approval_path, json=approval(current))
    approved = request("POST", approval_path, json=approval(current))
    assert approved["status"] == "approved" and approved["official_reference"] is None
    assert all(approved["approval"][key] == value for key, value in approval(current).items())
    case_path = f"/cases/{approved['case_id']}"
    case = request("GET", case_path)
    assert case["external_status"] == "not_submitted" and case["external_status_source"] == "none"
    step(10, "Correct and approve", "stale version and stale hash rejected · v2 approved")

    pdf_path = f"{complaint_path}/pdf"
    denied("GET", pdf_path)
    pdf = request("GET", pdf_path)
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-") and b"NotoNastaliqUrdu" in pdf.content
    if extractor := shutil.which("pdftotext"):
        text = subprocess.run(  # noqa: S603
            [extractor, "-", "-"], input=pdf.content, check=True, capture_output=True
        ).stdout.decode()
        assert re.search(r"[\u0600-\u06ff]", text)
    assert current["content"]["language"] == "ur"
    step(11, "Download approved PDF", "valid PDF · Urdu text and embedded Nastaliq font")

    # 12–14. Record worker actions and verify the timeline; this never opens or calls an outside service.
    refs = request("GET", "/protection/resources", params={"jurisdiction": "punjab", "topic": "wage_payment"})["items"]
    authority = approved["authority"]
    # Handoff and reference requests must name the exact approved version and content hash (audit C7).
    authority_input = {**approval(current), **({"authority_id": authority["authority_id"]} if authority else {})}
    handoff = f"{complaint_path}/handoff"
    portal = {"action": "portal_opened", **authority_input}
    denied("POST", handoff, json=portal)
    if authority and authority["portal_url"]:
        assert authority["verification_status"] == "verified" and authority in refs
        assert request("POST", handoff, json=portal)["status"] == "portal_opened"
        handoff_detail = "verified portal opening recorded"
    else:
        if authority is None:
            assert not refs
        error = request("POST", handoff, 422, json=portal)
        assert error["message"] == "No verified portal is available for this complaint."
        handoff_detail = "no verified Punjab wage portal available"
    assert request("GET", case_path)["external_status"] == "not_submitted"
    reference_input = {"official_reference": REFERENCE, **authority_input}
    assert request("POST", f"{complaint_path}/reference", 409, json=reference_input)["code"] == "CONFLICT"
    step(12, "Check official handoff", f"{handoff_detail} · still not submitted")

    confirmation = {"action": "submission_confirmed_by_user", **authority_input}
    assert request("POST", handoff, json=confirmation)["status"] == "submission_confirmed"
    denied("POST", f"{complaint_path}/reference", json=reference_input)
    reference = request("POST", f"{complaint_path}/reference", json=reference_input)
    assert reference["official_reference"] == REFERENCE and reference["status"] == "reference_received"
    step(13, "Record user-supplied reference", "worker explicitly confirmed submission · synthetic reference saved")

    cases = request("GET", "/cases", params={"include_timeline": True})
    assert len(cases) == 1 and cases[0]["case_id"] == case["case_id"]
    tracked = cases[0]
    assert tracked["complaint_version"] == current["version"] and tracked["evidence_ids"] == [evidence_id]
    assert tracked["external_status"] == "reference_received" and tracked["external_status_source"] == "user"
    assert tracked["official_reference"] == REFERENCE
    assert {"created", "handoff", "external_status_recorded", "reference_recorded"} <= {
        event["kind"] for event in tracked["timeline"]
    }
    assert request("GET", "/cases", headers=other, params={"include_timeline": True}) == []
    denied("GET", case_path)
    denied("GET", f"{case_path}/report")
    denied("POST", f"{case_path}/evidence", json={"evidence_id": evidence_id})
    report = request("GET", f"{case_path}/report")
    assert report.content.startswith(b"%PDF-")
    archive = request("GET", "/account/export", params={"format": "zip"})
    with ZipFile(BytesIO(archive.content)) as exported:
        assert exported.read(f"evidence/{evidence_id}.png") == recorded.receipt
        assert all(
            exported.read(f"complaints/{draft['complaint_id']}-v{version}.pdf").startswith(b"%PDF-")
            for version in (1, 2)
        )
    step(14, "Track the case", f"reference received · source user · {len(tracked['timeline'])} timeline events")
    return pdf.content


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    renderer = shutil.which("pdftoppm")
    if renderer is None:
        parser.error("pdftoppm from Poppler is needed to render the demo PNG.")
    print("Phase 4/5 local demo | synthetic data | RECORDED FAKE Gemini | live Gemini not run")
    with TemporaryDirectory(prefix="haqmera-phase45-") as directory, demo_client("local-dev", Path(directory)) as demo:
        pdf = run_demo(*demo, emit=print)
    args.output.mkdir(parents=True, exist_ok=True)
    pdf_path = args.output / "complaint-ur.pdf"
    pdf_path.write_bytes(pdf)
    subprocess.run(  # noqa: S603
        [renderer, "-r", "108", "-png", str(pdf_path), str(args.output / "complaint-ur")], check=True
    )
    print(f"Urdu PDF and PNG pages written to {args.output}")


if __name__ == "__main__":
    main()
