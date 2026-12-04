"""Production smoke test for Phases 3-5 against the deployed API, with real Identity Platform sign-in.

Creates two throwaway email accounts (synthetic data only), exercises the paths that depend on cloud
infrastructure (Firestore indexes, private GCS bucket, shared evidence-URL secret, Vertex Gemini, PDF rendering,
cross-user isolation), then deletes both accounts through the API. Prints one line per check, no personal data.

Usage: FIREBASE_WEB_API_KEY=... uv run python scripts/smoke_prod.py [base_url; defaults to HAQMERA_API_ORIGIN]
The key is the project's public Firebase browser key (identity toolkit); it is not a server secret.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from datetime import timedelta
from io import BytesIO

import httpx

from haqmera.schemas.common import pakistan_today

BASE = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HAQMERA_API_ORIGIN", "")).rstrip("/")
if not BASE.startswith("https://"):
    raise SystemExit("Pass the HTTPS backend origin or set HAQMERA_API_ORIGIN.")
KEY = os.environ["FIREBASE_WEB_API_KEY"]
IDT = "https://identitytoolkit.googleapis.com/v1/accounts"
DAY = (pakistan_today() - timedelta(days=1)).isoformat()
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}".rstrip(), flush=True)


def sign_up(http: httpx.Client) -> dict[str, str]:
    email = f"smoke-{uuid.uuid4().hex[:12]}@example.com"
    r = http.post(
        f"{IDT}:signUp",
        params={"key": KEY},
        json={"email": email, "password": uuid.uuid4().hex, "returnSecureToken": True},
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['idToken']}"}


def receipt_png() -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (520, 240), "white")
    canvas = ImageDraw.Draw(image)
    canvas.rectangle((20, 20, 500, 220), outline="#333333", width=2)
    canvas.multiline_text(
        (40, 40),
        f"SYNTHETIC SALARY RECEIPT\n\nDemo workshop\nPayment date: {DAY}\nAmount paid: PKR 800.00",
        fill="#111111",
        spacing=8,
    )
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def main() -> int:
    with httpx.Client(timeout=90) as idt, httpx.Client(base_url=f"{BASE}/api/v1", timeout=90) as api:
        owner, other = sign_up(idt), sign_up(idt)

        def call(method, path, *, headers=owner, **kw):
            return api.request(method, path, headers=headers, **kw)

        try:
            check("health", httpx.get(f"{BASE}/ready", timeout=30).json()["data"]["status"] == "ready")
            consents = {"store_profile_details": True, "store_employment_details": True, "store_wage_records": True}
            for h in (owner, other):
                r = call("PATCH", "/profile/consents", headers=h, json={"consents": consents})
                check("consents", r.status_code == 200, str(r.status_code))
            r = call(
                "POST",
                "/employment",
                json={
                    "province": "punjab",
                    "occupation": "workshop helper",
                    "employment_type": "daily_wage",
                    "start_date": DAY,
                    "wage_amount_pkr": "1200",
                    "wage_period": "daily",
                    "payment_schedule": "daily",
                    "hours_per_day": "8",
                },
            )
            check("employment create", r.status_code == 201, str(r.status_code))
            job = r.json()["data"]["employment_id"]
            period = {"start": DAY, "end": DAY, "employment_id": job}

            # Phase 3: diary (Firestore indexes + transactions), idempotency, ledger, reports in GCS.
            body = {"employment_id": job, "kind": "work_day", "work_date": DAY, "hours_worked": "8"}
            r1 = call("POST", "/diary/records", headers={**owner, "Idempotency-Key": "smoke-att"}, json=body)
            r2 = call("POST", "/diary/records", headers={**owner, "Idempotency-Key": "smoke-att"}, json=body)
            check(
                "diary create + idempotent retry",
                r1.status_code == 201
                and r2.status_code in (200, 201)
                and r1.json()["data"]["record_id"] == r2.json()["data"]["record_id"],
                f"{r1.status_code}/{r2.status_code}",
            )
            r = call(
                "POST",
                "/wages",
                headers={**owner, "Idempotency-Key": "smoke-wage"},
                json={"work_date": DAY, "amount_received_pkr": "800", "hours_worked": "8"},
            )
            check("wage entry", r.status_code in (200, 201), str(r.status_code))
            r = call("GET", "/wages/analysis", params=period)
            tot = r.json()["data"]["totals"] if r.status_code == 200 else {}
            check(
                "ledger analysis (indexes)",
                r.status_code == 200
                and tot.get("status") == "complete"
                and float(tot.get("expected_pkr", 0)) == 1200
                and float(tot.get("received_pkr", 0)) == 800,
                f"{r.status_code} {tot.get('status')} owed={tot.get('outstanding_pkr')}",
            )
            r = call(
                "POST",
                "/reports/wages",
                headers={**owner, "Idempotency-Key": "smoke-report"},
                json={"kind": "daily_statement", "language": "ur", "start": DAY, "end": DAY, "employment_id": job},
            )
            rid = r.json()["data"].get("report_id") if r.status_code in (200, 201) else None
            pdf = call("GET", f"/reports/{rid}/download") if rid else None
            check(
                "Urdu PDF report via private bucket",
                bool(pdf) and pdf.status_code == 200 and pdf.content[:4] == b"%PDF",
                f"{r.status_code} {pdf.status_code if pdf else '-'} {len(pdf.content) if pdf else 0}B",
            )
            check(
                "report cross-user denied",
                bool(rid) and call("GET", f"/reports/{rid}/download", headers=other).status_code in (403, 404),
            )

            # Phase 5: vault in GCS, signed URL with shared secret, live multimodal extraction, isolation.
            png = receipt_png()
            r = call(
                "POST",
                "/evidence/upload",
                headers={**owner, "Idempotency-Key": "smoke-ev"},
                data={"category": "salary_receipt"},
                files={"file": ("receipt.png", png, "image/png")},
            )
            check("evidence upload", r.status_code == 201, str(r.status_code))
            eid = r.json()["data"]["evidence_id"]
            url = call("GET", f"/evidence/{eid}/url").json()["data"]["url"]
            got = httpx.get(
                url if url.startswith("http") else f"{BASE}{url}",
                headers=owner if not url.startswith("http") else None,
                timeout=60,
            )
            check("evidence signed download", got.status_code == 200 and got.content == png, f"{got.status_code}")
            check(
                "evidence cross-user denied",
                all(
                    call("GET", p, headers=other).status_code in (403, 404)
                    for p in (f"/evidence/{eid}", f"/evidence/{eid}/url")
                ),
            )
            t = time.perf_counter()
            r = call("POST", "/evidence/analyse", json={"evidence_id": eid})
            ms = (time.perf_counter() - t) * 1000
            x = r.json().get("data") or {}
            fields = {f["name"]: f["value"] for f in x.get("fields", [])}
            check(
                "live receipt extraction (Gemini)",
                r.status_code == 201
                and x.get("status") == "proposed"
                and all(f["review"] == "proposed" for f in x.get("fields", [])),
                f"{r.status_code} calls={x.get('model_calls')} {ms:.0f}ms fields={sorted(fields)}",
            )
            check(
                "extraction read amount",
                "800" in str(fields.get("payment_amount", "")),
                str(fields.get("payment_amount")),
            )

            # Phase 4: rights answer (retrieval + Gemini), sources, protection resources.
            s = call("POST", "/sessions").json()["data"]["session_id"]
            t = time.perf_counter()
            r = call(
                "POST",
                "/rights/ask",
                json={
                    "session_id": s,
                    "text": "میرے مالک نے پچھلے مہینے کی پوری تنخواہ نہیں دی، میرے کیا حقوق ہیں؟",
                    "client_language": "ur",
                    "client_script": "native",
                },
            )
            ms = (time.perf_counter() - t) * 1000
            ans = next(
                (
                    res["data"]["answer"]
                    for res in (r.json().get("data") or {}).get("results", [])
                    if "answer" in res.get("data", {})
                ),
                None,
            )
            cites = [c for cl in (ans or {}).get("claims", []) for c in cl["citations"]]
            check(
                "rights ask (Urdu)",
                r.status_code == 200
                and ans is not None
                and ans["language"] == "ur"
                and all(c["verification_status"] == "verified" for c in cites),
                f"{r.status_code} claims={len((ans or {}).get('claims', []))} citations={len(cites)} "
                f"calls={(ans or {}).get('model_calls')} {ms:.0f}ms",
            )
            check("rights sources", call("GET", "/rights/sources").status_code == 200)
            check(
                "protection resources",
                call("GET", "/protection/resources", params={"jurisdiction": "punjab"}).status_code == 200,
            )
            r = call("POST", "/complaints/investigate", json={**period, "issue": "unpaid_wages", "evidence_ids": [eid]})
            inv = r.json().get("data") or {}
            check(
                "investigation (0 model calls)",
                r.status_code == 201 and inv.get("model_calls") == 0,
                f"{r.status_code} owed={inv.get('outstanding_pkr')}",
            )
        finally:
            for h in (owner, other):
                r = call("DELETE", "/account", headers=h, json={"confirmation": "DELETE MY ACCOUNT"})
                gone = (r.json().get("data") or {}).get("auth_account_deleted") if r.status_code == 200 else None
                check(
                    "account deletion (data + sign-in account)",
                    r.status_code == 200 and gone is True,
                    f"{r.status_code} auth_deleted={gone}",
                )
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
