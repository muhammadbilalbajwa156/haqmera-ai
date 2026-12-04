import { expect, test, type Page, type Route } from "@playwright/test";
import type { CaseDetail, Complaint, EvidenceDetail, Extraction, HelpNearby, Investigation, Office, PortalList } from "../api/cases";

const evidence: EvidenceDetail = {
  evidence_id: "evidence-test-1", category: "salary_receipt", title: "Test receipt", content_type: "text/plain",
  size_bytes: 43, scan_status: "not_scanned", status: "active", sha256: "a".repeat(64), retention_until: "2027-01-01",
  created_at: "2026-01-01T10:00:00Z", linked_record_ids: [], case_ids: [],
  extraction_ids: ["extraction-test-1"], access_history: [], access_count_returned: 0,
};
const extraction: Extraction = {
  extraction_id: "extraction-test-1", evidence_id: evidence.evidence_id, status: "proposed",
  warnings: [], authenticity_note: "A readable document does not prove that it is authentic.",
  fields: [
    { name: "payment_amount", value: "123", review: "proposed", confidence: "high", readable: true },
    { name: "payment_date", value: null, review: "proposed", confidence: "low", readable: false },
  ],
};
const citation = {
  source_id: "source-test", title: "Test legal source", section_ref: "Test section 1", verification_status: "verified",
  jurisdiction: "punjab" as const, official_url: "https://example.com/worker-law", effective_date: "2025-01-01",
  last_verified: "2026-01-01",
};
const investigation: Investigation = {
  investigation_id: "investigation-test-1", period_start: "2026-01-01", period_end: "2026-01-31", issue: "unpaid_wages",
  jurisdiction: "punjab", user_account: "Fictional worker report.", outstanding_pkr: "123.00", confirmed: [], unverified: [],
  calculations: [{ key: "expected_pkr", value: "250.00", provenance: "system_calculated", confirmed: true, record_ids: [], evidence_ids: [], citations: [] }],
  missing_evidence: ["no_contract"], evidence_ids: [evidence.evidence_id], legal_references: [citation],
  uncertainties: [], next_steps: ["review_findings"], assessment_concerns: [],
};
const authority = {
  authority_id: "authority-test-1", name: "Test verified authority", verification_status: "verified", emergency: false,
  portal_url: "https://test.gov.pk/complaints", source_url: "https://test.gov.pk/source", required_documents: [],
};
const portals: PortalList = {
  portals: [{ authority, name: authority.name, note: "Worker submits the complaint directly.", steps: ["Test portal instructions"], needs_native_review: false }],
  other_contacts: [],
};
const version = {
  version: 1, content_sha256: "a".repeat(64), investigation_id: investigation.investigation_id,
  created_at: "2026-01-01T10:00:00Z", content: {
    worker_name: "Test Worker", worker_contact: null, employer_name: "Example Employer", employer_address: null,
    description: "Fictional complaint draft", requested_resolution: "Review the ledger", evidence_ids: [evidence.evidence_id],
    language: "en" as const, authority_id: authority.authority_id, issue: "unpaid_wages" as const,
    employment_summary: [], relevant_dates: [], calculations: [], payment_history: [], legal_references: [citation],
  },
};
const draft: Complaint = { complaint_id: "complaint-test-1", current_version: 1, versions: [version], version_lock: 4, status: "awaiting_review" };
const binding = { version: 1, content_sha256: version.content_sha256 };
const approved: Complaint = { ...draft, authority, authority_id: authority.authority_id, status: "approved", approval: binding, case_id: "case-test-1" };
const submitted: Complaint = { ...approved, status: "submission_confirmed", submitted_version: 1 };
const caseDetail: CaseDetail = {
  case_id: "case-test-1", complaint_id: draft.complaint_id, complaint_version: 1, category: "unpaid_wages",
  internal_status: "open", external_status: "not_submitted", external_status_source: "none", evidence_ids: [],
  created_at: "2026-01-01T10:00:00Z",
  timeline: [{
    event_id: "event-test-1", kind: "created", actor: "system", detail_key: "case_created", params: {},
    at: "2026-01-01T10:00:00Z", complaint_version: 1,
  }],
};
const office: Office = {
  id: "office-test", name: "Test Labour Office", address: "Fictional office address", district: "Test District", kind: "labour",
  verification_status: "verified", retrieved_on: "2026-01-01", source_url: "https://example.com/office",
  phone: "5550100", phone_source_url: "https://example.com/office-contact", directions_label: "Get directions",
  directions_url: "https://www.google.com/maps/dir/?api=1&destination=Test+Office&destination_place_id=test-place&origin=ignored",
};
const nearby: HelpNearby = { status: "found", message: "Verified offices in your district.", offices: [office], emergency: [] };
const ids = { evidence: evidence.evidence_id, extraction: extraction.extraction_id, complaint: draft.complaint_id, case: caseDetail.case_id };
type Call = { path: string; url: URL; method: string; headers: Record<string, string>; body: string | null };
type Handler = (route: Route, call: Call) => Promise<void>;
const envelope = (route: Route, value: unknown, status = 200, headers?: Record<string, string>) =>
  route.fulfill({ status, headers, json: { ok: true, data: value, error: null, request_id: "request-test", schema_version: "1.0" } });
const failure = (route: Route, status: number, code: string, headers?: Record<string, string>) =>
  route.fulfill({ status, headers, json: { ok: false, data: null, error: { code, message: "Fixture failure", retryable: status >= 500 },
    request_id: "request-test", schema_version: "1.0" } });
const json = (call: Call) => JSON.parse(call.body ?? "null");
const mockPdf = "%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF";
const authStorage = {
  uid: "fictional-worker", email: "fixture@example.test", idToken: "fixture-token", refreshToken: "fixture-refresh", expiresAt: 4102444800000,
};

async function mock(page: Page, extras: Record<string, Handler> = {}) {
  const calls: Call[] = [];
  const read: Record<string, unknown> = {
    "/evidence": { items: [evidence], next_cursor: null }, ["/evidence/" + ids.evidence]: evidence,
    ["/evidence/extractions/" + ids.extraction]: extraction, "/complaints": [draft], ["/complaints/" + ids.complaint]: draft,
    "/complaints/portals": portals, "/employment": [], "/cases": [caseDetail], ["/cases/" + ids.case]: caseDetail,
    "/places/help-nearby": nearby,
  };
  await page.addInitScript(session => localStorage.setItem("haqmera.auth.v1", JSON.stringify(session)), authStorage);
  await page.route("**/api/v1/**", async route => {
    const req = route.request();
    const url = new URL(req.url());
    const language = url.searchParams.get("language") ?? new URL(page.url()).searchParams.get("lang") ?? "en";
    const localisation = { language, script: "native", direction: language === "en" ? "ltr" : "rtl" };
    const path = url.pathname.slice("/api/v1".length);
    const call = { path, url, method: req.method(), headers: req.headers(), body: req.postData() };
    calls.push(call);
    const handler = extras[call.method + " " + path];
    if (handler) await handler(route, call);
    else if (call.method === "GET" && path === "/onboarding/status") await envelope(route, {
      status: "completed", localisation, step: "review", question: "", speak_text: "", input_kind: "confirm",
      options: [], optional: false, answered: 13, total: 13, summary: {}, understood: {}, error: null,
    }, 200, { ETag: '"1"' });
    else if (call.method === "GET" && path === "/greeting") await envelope(route, {
      should_play: false, reason: "quiet_mode", localisation,
    });
    else if (call.method === "GET" && path === "/preferences") await envelope(route, {
      preferences: { language, script: "native", language_confirmed: true, auto_greeting: false, quiet_mode: true,
        accessibility_mode: "standard", text_size: "normal", assistant_voice: "female" }, localisation,
    });
    else if (call.method === "GET" && path === "/profile") await envelope(route, {
      display_name: "Test Worker", onboarding_completed: true, consents: { store_wage_records: true },
    });
    else if (call.method === "GET" && path in read) await envelope(route, read[path]);
    else await failure(route, 500, "UNEXPECTED_FIXTURE_REQUEST");
  });
  return {
    matching: (method: string, path: string) => calls.filter(call => call.method === method && call.path === path),
    last: (method: string, path: string) => calls.filter(call => call.method === method && call.path === path).at(-1)!,
  };
}

// The Phase 8 module harness mounts these screens under the shared AuthProvider with the supplied locale.
function go(page: Page, screen = "complaints", extra: Record<string, string> = {}) {
  const id = extra.case ?? extra.complaint;
  const params = { screen, lang: extra.language ?? "en", ...(id && { id }) };
  return page.goto("/?" + new URLSearchParams(params));
}
const button = (page: Page, name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" });
const input = (page: Page, name: string) => page.getByRole("textbox", { name, exact: true });
async function openEvidence(page: Page) {
  await go(page);
  await button(page, evidence.title!).click();
  await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
}
async function openExtraction(page: Page) {
  await openEvidence(page);
  await button(page, "Open extraction " + ids.extraction).click();
  await expect(page.getByText(extraction.authenticity_note, { exact: true })).toBeVisible();
}
async function enterPeriod(page: Page) {
  await go(page);
  await button(page, "Prepare complaint").click();
  await input(page, "Start date (YYYY-MM-DD)").fill("2026-01-01");
  await input(page, "End date (YYYY-MM-DD)").fill("2026-01-31");
}
async function chooseFile(page: Page, file: { name: string; mimeType: string; buffer: Buffer }) {
  const selected = page.waitForEvent("filechooser");
  await button(page, "Choose evidence file").click();
  await (await selected).setFiles(file);
}
const textFile = { name: "test.txt", mimeType: "text/plain", buffer: Buffer.from("Fictional evidence") };
const openComplaint = (page: Page) => go(page, "complaints", { complaint: ids.complaint });
const openCase = (page: Page) => go(page, "cases", { case: ids.case });
const casePath = "/cases/" + ids.case;
const complaintPath = "/complaints/" + ids.complaint;
const evidencePath = "/evidence/" + ids.evidence;
const extractionPath = "/evidence/extractions/" + ids.extraction;
async function clickInvestigation(page: Page) {
  await button(page, "Investigate").click();
  await expect(page.getByRole("heading", { name: "Investigation findings" })).toBeVisible();
}

test.describe("Evidence vault", () => {
  test("1. evidence list uses bearer auth and renders backend records", async ({ page }) => {
    const calls = await mock(page);
    await go(page);
    await expect(button(page, evidence.title!)).toBeVisible();
    expect(calls.last("GET", "/evidence").headers.authorization).toBe("Bearer fixture-token");
  });

  test("2. empty evidence vault shows its own empty state", async ({ page }) => {
    await mock(page, { "GET /evidence": route => envelope(route, { items: [], next_cursor: null }) });
    await go(page);
    await expect(page.getByText("No evidence yet.")).toBeVisible();
  });

  test("3. evidence list retries a storage failure", async ({ page }) => {
    let attempts = 0;
    await mock(page, { "GET /evidence": route => ++attempts === 1 ? failure(route, 503, "STORAGE_UNAVAILABLE")
      : envelope(route, { items: [evidence], next_cursor: null }) });
    await go(page);
    await expect(page.getByText("Service unavailable. Try again.")).toBeVisible();
    await button(page, "Retry").click();
    await expect(button(page, evidence.title!)).toBeVisible();
    expect(attempts).toBe(2);
  });

  test("4. pagination supplies the opaque cursor and preserves existing rows", async ({ page }) => {
    const calls = await mock(page, { "GET /evidence": (route, call) => envelope(route, call.url.searchParams.has("cursor") ?
      { items: [{ ...evidence, evidence_id: "page-2", title: "Second fixture" }], next_cursor: null } :
      { items: [evidence], next_cursor: "opaque:test+cursor" }) });
    await go(page);
    await button(page, "Load more evidence").click();
    await expect(button(page, "Second fixture")).toBeVisible();
    await expect(button(page, evidence.title!)).toBeVisible();
    expect(calls.last("GET", "/evidence").url.searchParams.get("cursor")).toBe("opaque:test+cursor");
  });

  test("5. detail displays retention, MIME and the actual scan state", async ({ page }) => {
    await mock(page);
    await openEvidence(page);
    await expect(page.getByText("Not scanned", { exact: true })).toBeVisible();
    await expect(page.getByText("2027-01-01", { exact: true })).toBeVisible();
    await expect(page.getByText("text/plain", { exact: true })).toBeVisible();
  });

  test("6. inaccessible evidence uses the server's not-found state", async ({ page }) => {
    await mock(page, { ["GET " + evidencePath]: route => failure(route, 404, "NOT_FOUND") });
    await openEvidence(page);
    await expect(page.getByText("This item is unavailable.")).toBeVisible();
    await expect(button(page, "Analyse evidence")).toHaveCount(0);
  });

  test("7. upload sends a keyed multipart request and waits for the saved detail", async ({ page }) => {
    const calls = await mock(page, { "POST /evidence/upload": route => envelope(route, evidence, 201) });
    await go(page);
    await expect(button(page, "Upload evidence")).toBeDisabled();
    await chooseFile(page, textFile);
    await button(page, "Salary receipt").click();
    await input(page, "File title (optional)").fill("Fictional receipt title");
    await button(page, "Upload evidence").click();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
    const upload = calls.last("POST", "/evidence/upload");
    expect(upload.headers["idempotency-key"]).toBeTruthy();
    expect(upload.headers["content-type"]).toContain("multipart/form-data;");
    expect(upload.body).toContain('name="file"; filename="test.txt"');
    expect(upload.body).toContain("salary_receipt");
    expect(upload.body).toContain("Fictional receipt title");
  });

  test("8. unsupported uploads are rejected before the API", async ({ page }) => {
    const calls = await mock(page);
    await go(page);
    await chooseFile(page, { name: "test.zip", mimeType: "application/zip", buffer: Buffer.from("fixture") });
    await expect(page.getByText("This file type or size is unsupported.")).toBeVisible();
    await expect(button(page, "Upload evidence")).toBeDisabled();
    expect(calls.matching("POST", "/evidence/upload")).toHaveLength(0);
  });

  test("9. oversize files stay local and leave upload disabled", async ({ page }) => {
    const calls = await mock(page);
    await go(page);
    await chooseFile(page, { ...textFile, buffer: Buffer.alloc(20 * 1024 * 1024 + 1) });
    await expect(page.getByText("This file type or size is unsupported.")).toBeVisible();
    expect(calls.matching("POST", "/evidence/upload")).toHaveLength(0);
  });

  test("10. cancellation hides progress and replays the same upload key", async ({ page }) => {
    let unblock: () => void = () => {};
    const pending = new Promise<void>(resolve => { unblock = resolve; });
    let attempts = 0;
    const calls = await mock(page, { "POST /evidence/upload": async route => {
      if (++attempts === 1) { await pending; await route.abort().catch(() => {}); }
      else await envelope(route, evidence, 200);
    } });
    if (process.env.P8_CASES_UPLOAD_BYTES) await page.addInitScript(() => {
      const send = XMLHttpRequest.prototype.send;
      XMLHttpRequest.prototype.send = function (body) {
        if (body instanceof FormData && body.has("category")) {
          setTimeout(() => this.upload.dispatchEvent(new ProgressEvent("progress", { lengthComputable: true, loaded: 50, total: 100 })), 10);
        }
        return send.call(this, body);
      };
    });
    await go(page);
    await chooseFile(page, textFile);
    await button(page, "Upload evidence").click();
    const indicator = page.getByRole("progressbar", { name: "Uploading…" });
    await expect(indicator).toBeVisible();
    if (process.env.P8_CASES_UPLOAD_BYTES) await expect(indicator).toHaveAttribute("aria-valuenow", /^\d+$/);
    await expect.poll(() => attempts).toBe(1);
    await button(page, "Cancel").click();
    unblock();
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await expect(page.getByText(/Upload cancelled/)).toBeVisible();
    await button(page, "Retry").click();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
    const uploads = calls.matching("POST", "/evidence/upload");
    expect(uploads).toHaveLength(2);
    expect(uploads[1]!.headers["idempotency-key"]).toBe(uploads[0]!.headers["idempotency-key"]);
  });

  test("11. failed upload retains the selected file and key for retry", async ({ page }) => {
    let attempts = 0;
    const calls = await mock(page, { "POST /evidence/upload": route => ++attempts === 1 ?
      failure(route, 503, "STORAGE_UNAVAILABLE") : envelope(route, evidence, 201) });
    await go(page);
    await chooseFile(page, textFile);
    await button(page, "Upload evidence").click();
    await expect(page.getByText("Service unavailable. Try again.")).toBeVisible();
    await expect(page.getByText(textFile.name, { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toHaveCount(0);
    await button(page, "Retry").click();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
    const uploads = calls.matching("POST", "/evidence/upload");
    expect(uploads[1]!.headers["idempotency-key"]).toBe(uploads[0]!.headers["idempotency-key"]);
  });

  test("12. wage storage is granted only after the worker chooses it", async ({ page }) => {
    let attempts = 0;
    const calls = await mock(page, {
      "POST /evidence/upload": route => ++attempts === 1 ? failure(route, 403, "CONSENT_REQUIRED") : envelope(route, evidence, 201),
      "PATCH /profile/consents": route => envelope(route, { consents: { store_wage_records: true } }),
    });
    await go(page);
    await chooseFile(page, textFile);
    await button(page, "Upload evidence").click();
    await expect(button(page, "Allow wage and evidence storage")).toBeVisible();
    expect(calls.matching("PATCH", "/profile/consents")).toHaveLength(0);
    await button(page, "Allow wage and evidence storage").click();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
    expect(json(calls.last("PATCH", "/profile/consents"))).toEqual({ consents: { store_wage_records: true } });
  });

  test("13. private fallback download requests a fresh URL and uses bearer auth on the app path", async ({ page }) => {
    const calls = await mock(page, {
      ["GET " + evidencePath + "/url"]: route => envelope(route, { url: "/api/v1" + evidencePath + "/download?token=fixture-token", expires_in: 60 }),
      ["GET " + evidencePath + "/download"]: route => route.fulfill({ contentType: "text/plain", body: "Fictional attachment" }),
    });
    await openEvidence(page);
    const pending = page.waitForEvent("download");
    await button(page, "Download evidence").click();
    expect((await pending).suggestedFilename()).toBe("haqmera-evidence.txt");
    const request = calls.last("GET", evidencePath + "/download");
    expect(request.headers.authorization).toBe("Bearer fixture-token");
    expect(request.url.searchParams.get("token")).toBe("fixture-token");
  });

  test("14. refuses off-site evidence download URLs outside the storage contract", async ({ page }) => {
    const requested = await mock(page, {
      ["GET " + evidencePath + "/url"]: route => envelope(route, { url: "https://example.test/private", expires_in: 60 }),
    });
    await openEvidence(page);
    await button(page, "Download evidence").click();
    await expect(page.getByText("Service unavailable. Try again.")).toBeVisible();
    expect(requested.matching("GET", evidencePath + "/download")).toHaveLength(0);
  });

  test("15. analysis starts only after a worker clicks and opens the saved extraction", async ({ page }) => {
    const calls = await mock(page, { "POST /evidence/analyse": route => envelope(route, extraction, 201) });
    await openEvidence(page);
    expect(calls.matching("POST", "/evidence/analyse")).toHaveLength(0);
    await button(page, "Analyse evidence").click();
    await expect(page.getByText(extraction.authenticity_note, { exact: true })).toBeVisible();
    expect(json(calls.last("POST", "/evidence/analyse"))).toEqual({ evidence_id: ids.evidence });
    expect(calls.last("GET", extractionPath).path).toBe(extractionPath);
  });

  test("16. unreadable extraction fields cannot be confirmed", async ({ page }) => {
    await mock(page);
    await openExtraction(page);
    await expect(page.getByText("Unreadable", { exact: true })).toBeVisible();
    await expect(button(page, "Confirm").nth(1)).toBeDisabled();
    await expect(button(page, "Save field decisions")).toBeDisabled();
  });

  test("17. extraction review sends only the selected zero-based decisions", async ({ page }) => {
    const calls = await mock(page, { ["POST " + extractionPath + "/review"]: route => envelope(route, {
      ...extraction, status: "reviewed", fields: [{ ...extraction.fields[0], review: "confirmed" }, { ...extraction.fields[1], review: "rejected" }],
    }) });
    await openExtraction(page);
    await button(page, "Confirm").nth(0).click();
    await button(page, "Reject").nth(1).click();
    await button(page, "Save field decisions").click();
    await expect(page.getByText("Rejected", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", extractionPath + "/review"))).toEqual({
      fields: [{ field_index: 0, decision: "confirmed" }, { field_index: 1, decision: "rejected" }],
    });
  });

  test("18. corrected extraction requires a value and keeps that value in the reviewed result", async ({ page }) => {
    const calls = await mock(page, { ["POST " + extractionPath + "/review"]: route => envelope(route, {
      ...extraction, fields: [{ ...extraction.fields[0], review: "corrected", corrected_value: "456" }, extraction.fields[1]],
    }) });
    await openExtraction(page);
    await button(page, "Correct").nth(0).click();
    await expect(button(page, "Save field decisions")).toBeDisabled();
    await input(page, "Corrected value").fill("456");
    await button(page, "Save field decisions").click();
    await expect(page.getByText("456", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", extractionPath + "/review")).fields).toEqual([{ field_index: 0, decision: "corrected", corrected_value: "456" }]);
  });

  test("19. stale extraction decisions are discarded and reloaded for review", async ({ page }) => {
    let read = 0;
    await mock(page, {
      ["GET " + extractionPath]: route => envelope(route, ++read === 1 ? extraction : {
        ...extraction, status: "reviewed", fields: [{ ...extraction.fields[0], review: "rejected" }],
      }),
      ["POST " + extractionPath + "/review"]: route => failure(route, 409, "CONFLICT"),
    });
    await openExtraction(page);
    await button(page, "Confirm").nth(0).click();
    await button(page, "Save field decisions").click();
    await expect(page.getByText("Rejected", { exact: true })).toBeVisible();
    await expect(page.getByText(/Reload and review the latest details/)).toBeVisible();
    expect(read).toBe(2);
  });
});

test.describe("Complaint preparation and handoff", () => {
  test("20. invalid calendar dates never start an investigation", async ({ page }) => {
    const calls = await mock(page);
    await enterPeriod(page);
    await input(page, "End date (YYYY-MM-DD)").fill("2026-02-30");
    await button(page, "Investigate").click();
    await expect(page.getByText("Check the details and try again.")).toBeVisible();
    expect(calls.matching("POST", "/complaints/investigate")).toHaveLength(0);
  });

  test("21. investigation passes job, selected evidence and worker account", async ({ page }) => {
    const calls = await mock(page, {
      "GET /employment": route => envelope(route, [{ employment_id: "job-test", employer_name: "Example Employer", is_primary: false }]),
      "POST /complaints/investigate": route => envelope(route, investigation, 201),
    });
    await enterPeriod(page);
    await input(page, "Your account of what happened").fill("Fictional worker report.");
    await button(page, "Example Employer").click();
    await button(page, evidence.title!).click();
    await clickInvestigation(page);
    const request = calls.last("POST", "/complaints/investigate");
    expect(request.headers["idempotency-key"]).toBeTruthy();
    expect(json(request)).toEqual({
      issue: "unpaid_wages", start: "2026-01-01", end: "2026-01-31", employment_id: "job-test",
      evidence_ids: [ids.evidence], user_account: "Fictional worker report.",
    });
    await expect(page.getByText("123.00", { exact: true })).toBeVisible();
    await expect(page.getByText("Test section 1", { exact: true })).toBeVisible();
    await expect(page.getByText("No contract", { exact: true })).toBeVisible();
  });

  test("22. incomplete ledger does not invent an outstanding balance or a citation", async ({ page }) => {
    await mock(page, { "POST /complaints/investigate": route => envelope(route, { ...investigation, outstanding_pkr: null, legal_references: [] }, 201) });
    await enterPeriod(page);
    await clickInvestigation(page);
    await expect(page.getByText("Outstanding amount is unavailable for this period.")).toBeVisible();
    await expect(page.getByText("No verified legal references returned.")).toBeVisible();
  });

  test("23. generate retries the same payload and idempotency key", async ({ page }) => {
    let attempts = 0;
    const calls = await mock(page, {
      "POST /complaints/investigate": route => envelope(route, investigation, 201),
      "POST /complaints/generate": route => ++attempts === 1 ? failure(route, 503, "STORAGE_UNAVAILABLE") : envelope(route, draft, 201),
    });
    await enterPeriod(page);
    await clickInvestigation(page);
    await button(page, authority.name).click();
    await button(page, "Urdu").click();
    await button(page, "Generate draft").click();
    await expect(page.getByText("Service unavailable. Try again.")).toBeVisible();
    await button(page, "Retry").click();
    await expect(page.getByRole("heading", { name: "Current complaint" })).toBeVisible();
    const [first, second] = calls.matching("POST", "/complaints/generate");
    expect(first!.headers["idempotency-key"]).toBeTruthy();
    expect(second!.headers["idempotency-key"]).toBe(first!.headers["idempotency-key"]);
    expect(json(second!)).toEqual({ investigation_id: investigation.investigation_id, language: "ur", authority_id: authority.authority_id });
  });

  test("24. saved complaint emptiness comes from the API", async ({ page }) => {
    await mock(page, { "GET /complaints": route => envelope(route, []) });
    await go(page);
    await button(page, "Saved complaints").click();
    await expect(page.getByText("No saved complaints yet.")).toBeVisible();
  });

  for (const [language, labels] of [
    ["en", ["Employment type", "Daily wage", "Factory worker", "Lahore", "Punjab", "Period start", "Unexplained deductions (PKR)"]],
    ["ur", ["ملازمت کی قسم", "یومیہ اجرت", "فیکٹری ورکر", "لاہور", "پنجاب", "مدت کا آغاز", "بغیر وضاحت کی کٹوتیاں (PKR)"]],
    ["pa", ["نوکری دی قسم", "دیہاڑی", "فیکٹری دا مزدور", "لاہور", "پنجاب", "مدت دا شروع", "وضاحت توں بغیر کٹوتیاں (PKR)"]],
  ] as const) {
    test(`renders complaint facts in ${language} while preserving worker-entered text`, async ({ page }) => {
      const fact = (key: string, value: string) => ({ ...investigation.calculations[0]!, key, value });
      const content = {
        ...version.content,
        legal_references: [],
        employment_summary: [
          fact("employment_type", "daily_wage"), fact("occupation", "factory_worker"),
          fact("district", "Lahore"), fact("province", "punjab"), fact("employer_name", "factory_worker"),
        ],
        relevant_dates: [fact("period_start", "2026-01-01")],
        calculations: [fact("unexplained_deductions_pkr:2026-01-01..2026-01-31", "15.00")],
      };
      await mock(page, {
        ["GET " + complaintPath]: route => envelope(route, { ...draft, versions: [{ ...version, content }] }),
      });
      await go(page, "complaints", { complaint: ids.complaint, language });
      for (const label of labels) await expect(page.getByText(label, { exact: true })).toBeVisible();
      await expect(page.getByText("factory_worker", { exact: true })).toHaveCount(1);
      await expect(page.getByText("2026-01-01..2026-01-31", { exact: true })).toBeVisible();
      await expect(page.getByText("15.00", { exact: true })).toBeVisible();
    });
  }

  test("25. edits send only changes with the current lock, then fetch a new review binding", async ({ page }) => {
    let saved = false;
    const next = { ...version, version: 2, content_sha256: "b".repeat(64), content: { ...version.content, description: "Fictional correction" } };
    const latest = { ...draft, current_version: 2, version_lock: 5, versions: [version, next] };
    const calls = await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, saved ? latest : draft),
      ["PATCH " + complaintPath]: route => { saved = true; return envelope(route, latest); },
      ["POST " + complaintPath + "/approve"]: route => envelope(route, { ...latest, approval: { version: 2, content_sha256: next.content_sha256 } }),
    });
    await openComplaint(page);
    await button(page, "Edit draft").click();
    await input(page, "Description").fill(next.content.description);
    await button(page, "Save edits").click();
    await expect(page.getByText(next.content.description, { exact: true })).toBeVisible();
    expect(json(calls.last("PATCH", complaintPath))).toEqual({ base_lock: 4, patch: { description: next.content.description } });
    await expect.poll(() => calls.matching("GET", complaintPath).length).toBe(2);
    await button(page, "Review this version").click();
    await button(page, "I approve this exact version").click();
    await expect.poll(() => calls.matching("POST", complaintPath + "/approve").length).toBe(1);
    expect(json(calls.last("POST", complaintPath + "/approve"))).toEqual({ version: 2, content_sha256: next.content_sha256 });
  });

  test("26. opening review alone never approves a draft", async ({ page }) => {
    const calls = await mock(page);
    await openComplaint(page);
    await button(page, "Review this version").click();
    await expect(button(page, "I approve this exact version")).toBeVisible();
    expect(calls.matching("POST", complaintPath + "/approve")).toHaveLength(0);
    await button(page, "Cancel").click();
    await expect(button(page, "I approve this exact version")).toHaveCount(0);
  });

  test("27. approval sends exact version and digest before enabling handoff", async ({ page }) => {
    const calls = await mock(page, { ["POST " + complaintPath + "/approve"]: route => envelope(route, approved) });
    await openComplaint(page);
    await expect(button(page, "Open official portal")).toHaveCount(0);
    await button(page, "Review this version").click();
    await button(page, "I approve this exact version").click();
    await expect(button(page, "Open official portal")).toBeVisible();
    expect(json(calls.last("POST", complaintPath + "/approve"))).toEqual(binding);
  });

  test("28. approval conflict removes the stale confirmation and reloads", async ({ page }) => {
    let reads = 0;
    await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, ++reads === 1 ? draft : {
        ...draft, current_version: 2, versions: [version, { ...version, version: 2, content: { ...version.content, description: "Updated elsewhere" } }],
      }),
      ["POST " + complaintPath + "/approve"]: route => failure(route, 409, "CONFLICT"),
    });
    await openComplaint(page);
    await button(page, "Review this version").click();
    await button(page, "I approve this exact version").click();
    await expect(page.getByText("Updated elsewhere")).toBeVisible();
    await expect(button(page, "I approve this exact version")).toHaveCount(0);
    await expect(page.getByText(/Reload and review the latest details/)).toBeVisible();
  });

  test("29. private complaint PDF uses the displayed version", async ({ page }) => {
    const calls = await mock(page, { ["GET " + complaintPath + "/pdf"]: route => route.fulfill({ contentType: "application/pdf", body: mockPdf }) });
    await openComplaint(page);
    const download = page.waitForEvent("download");
    await button(page, "Download complaint PDF").click();
    expect((await download).suggestedFilename()).toBe("haqmera-complaint.pdf");
    expect(calls.last("GET", complaintPath + "/pdf").url.searchParams.get("version")).toBe("1");
  });

  test("30. Punjabi explanation requests native script and renders backend text", async ({ page }) => {
    const calls = await mock(page, { ["GET " + complaintPath + "/explanation"]: route => envelope(route,
      { language: "pa", direction: "rtl", text: "ایہ شکایت دا مسودہ اے۔" }) });
    await go(page, "complaints", { complaint: ids.complaint, language: "pa" });
    await button(page, "وضاحت پڑھو").click();
    await expect(page.getByText("ایہ شکایت دا مسودہ اے۔")).toBeVisible();
    const query = calls.last("GET", complaintPath + "/explanation").url.searchParams;
    expect([query.get("language"), query.get("script"), query.get("version")]).toEqual(["pa", "native", "1"]);
  });

  test("31. portal search uses issue, jurisdiction and native language", async ({ page }) => {
    const calls = await mock(page);
    await go(page, "complaints", { language: "ur" });
    await button(page, "سرکاری پورٹل").click();
    await button(page, "سوشل سکیورٹی").click();
    await button(page, "پنجاب").click();
    await expect(page.getByText("Test portal instructions")).toBeVisible();
    const query = calls.last("GET", "/complaints/portals").url.searchParams;
    expect([query.get("issue"), query.get("jurisdiction"), query.get("language"), query.get("script")])
      .toEqual(["social_security", "punjab", "ur", "native"]);
  });

  test("32. portal directory suppresses unsafe links and unverified entries", async ({ page }) => {
    await mock(page, { "GET /complaints/portals": route => envelope(route, {
      portals: [
        { ...portals.portals[0], authority: { ...authority, portal_url: "https://example.test/wrong" } },
        { ...portals.portals[0], name: "Unverified office", authority: { ...authority, authority_id: "bad", verification_status: "unverified" } },
      ], other_contacts: [],
    }) });
    await go(page);
    await button(page, "Official portals").click();
    await expect(page.getByText("Test portal instructions")).toBeVisible();
    await expect(page.getByText("Unverified office")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Open official portal" })).toHaveCount(0);
  });

  test("33. submission and reference are separate worker actions after approval", async ({ page }) => {
    const calls = await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, approved),
      ["POST " + complaintPath + "/handoff"]: route => envelope(route, submitted),
      ["POST " + complaintPath + "/reference"]: route => envelope(route, { ...submitted, status: "reference_received", official_reference: "TEST-REF" }),
    });
    await openComplaint(page);
    await expect(input(page, "Official reference")).toHaveCount(0);
    await button(page, "I submitted the complaint myself").click();
    expect(calls.matching("POST", complaintPath + "/handoff")).toHaveLength(0);
    await button(page, "Confirm").click();
    await input(page, "Official reference").fill("TEST-REF");
    await button(page, "Save official reference").click();
    await expect(page.getByText("TEST-REF", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", complaintPath + "/handoff"))).toEqual({ ...binding, authority_id: authority.authority_id, action: "submission_confirmed_by_user" });
    expect(json(calls.last("POST", complaintPath + "/reference"))).toEqual({ ...binding, authority_id: authority.authority_id, official_reference: "TEST-REF" });
  });

  test("34. opening a verified portal and attesting to opening never submits", async ({ page }) => {
    const calls = await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, approved),
      ["POST " + complaintPath + "/handoff"]: route => envelope(route, { ...approved, status: "portal_opened" }),
    });
    await page.addInitScript(() => {
      window.open = (url?: string | URL) => { document.documentElement.dataset.openedLink = String(url); return null; };
    });
    await openComplaint(page);
    await button(page, "Open official portal").click();
    await expect(page.locator("html")).toHaveAttribute("data-opened-link", authority.portal_url);
    expect(calls.matching("POST", complaintPath + "/handoff")).toHaveLength(0);
    await button(page, "I opened the portal").click();
    await expect(page.getByText("Portal opened", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", complaintPath + "/handoff")).action).toBe("portal_opened");
    await expect(input(page, "Official reference")).toHaveCount(0);
  });

  test("35. unassigned complaint can record worker submission without an authority ID", async ({ page }) => {
    const unassigned = { ...approved, authority: null, versions: [{ ...version, content: { ...version.content, authority_id: null } }] };
    const calls = await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, unassigned),
      ["POST " + complaintPath + "/handoff"]: route => envelope(route, { ...unassigned, submitted_version: 1, status: "submission_confirmed" }),
    });
    await openComplaint(page);
    await expect(page.getByText("No verified portal is available for this complaint.")).toBeVisible();
    await button(page, "I submitted the complaint myself").click();
    await button(page, "Confirm").click();
    await expect(input(page, "Official reference")).toBeVisible();
    expect(json(calls.last("POST", complaintPath + "/handoff"))).toEqual({ ...binding, action: "submission_confirmed_by_user" });
  });

  test("36. reference after an amendment remains bound to the submitted version", async ({ page }) => {
    const amendment = { ...submitted, current_version: 2, approval: null, versions: [version, {
      ...version, version: 2, content_sha256: "b".repeat(64), content: { ...version.content, authority_id: "changed-authority" },
    }] };
    const calls = await mock(page, {
      ["GET " + complaintPath]: route => envelope(route, amendment),
      ["POST " + complaintPath + "/reference"]: route => envelope(route, { ...amendment, official_reference: "REF-AMEND" }),
    });
    await openComplaint(page);
    await input(page, "Official reference").fill("REF-AMEND");
    await button(page, "Save official reference").click();
    await expect(page.getByText("REF-AMEND")).toBeVisible();
    expect(json(calls.last("POST", complaintPath + "/reference"))).toEqual({ ...binding, authority_id: authority.authority_id, official_reference: "REF-AMEND" });
  });
});

test.describe("My Cases", () => {
  test("37. active list starts with the active server filter and opens detail by ID", async ({ page }) => {
    const calls = await mock(page);
    await go(page, "cases");
    await button(page, "Unpaid wages · " + ids.case).click();
    await expect(page.getByRole("heading", { name: "Case timeline" })).toBeVisible();
    expect(calls.last("GET", "/cases").url.searchParams.get("status")).toBe("active");
    expect(calls.last("GET", casePath).path).toBe(casePath);
  });

  test("38. resolved filter can show an empty result without borrowing active cases", async ({ page }) => {
    const calls = await mock(page, { "GET /cases": (route, call) => envelope(route, call.url.searchParams.get("status") === "resolved" ? [] : [caseDetail]) });
    await go(page, "cases");
    await button(page, "Resolved").click();
    await expect(page.getByText("No cases in this view.")).toBeVisible();
    await expect(button(page, "Unpaid wages · " + ids.case)).toHaveCount(0);
    expect(calls.last("GET", "/cases").url.searchParams.get("status")).toBe("resolved");
  });

  test("39. a case-list error retries the currently chosen server filter", async ({ page }) => {
    let attempts = 0;
    await mock(page, { "GET /cases": route => ++attempts === 1 ? failure(route, 503, "INTERNAL_ERROR") : envelope(route, [caseDetail]) });
    await go(page, "cases");
    await button(page, "Retry").click();
    await expect(button(page, "Unpaid wages · " + ids.case)).toBeVisible();
    expect(attempts).toBe(2);
  });

  test("40. case state, reported authority state and official reference are independent fields", async ({ page }) => {
    await mock(page, { ["GET " + casePath]: route => envelope(route, { ...caseDetail,
      internal_status: "resolved", external_status: "under_review", external_status_source: "user", official_reference: "CASE-FIXTURE-ABC",
    }) });
    await openCase(page);
    await expect(page.getByText("Resolved", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Under review", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("CASE-FIXTURE-ABC", { exact: true })).toBeVisible();
    await expect(page.getByText("User", { exact: true })).toBeVisible();
  });

  test("41. an empty timeline shows no invented milestones", async ({ page }) => {
    await mock(page, { ["GET " + casePath]: route => envelope(route, { ...caseDetail, timeline: [] }) });
    await openCase(page);
    await expect(page.getByText("No timeline entries yet.")).toBeVisible();
    await expect(page.getByText("Created", { exact: true })).toHaveCount(0);
    await expect(page.getByText("No official reference recorded")).toBeVisible();
  });

  test("42. note-only follow-up writes note and refreshes server timeline", async ({ page }) => {
    let saved = false;
    const noted = { ...caseDetail, timeline: [...caseDetail.timeline, {
      ...caseDetail.timeline[0], event_id: "event-note", kind: "note_added", note: "Fictional note",
    }] };
    const calls = await mock(page, {
      ["GET " + casePath]: route => envelope(route, saved ? noted : caseDetail),
      ["POST " + casePath + "/follow-up"]: route => { saved = true; return envelope(route, noted); },
    });
    await openCase(page);
    await input(page, "Case note").fill("Fictional note");
    await button(page, "Save note or follow-up").click();
    await expect(page.getByText("Fictional note", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", casePath + "/follow-up"))).toEqual({ note: "Fictional note", documents_requested: false });
  });

  test("43. scheduled follow-up retries the same key and honours documents requested", async ({ page }) => {
    let writes = 0;
    const next = { ...caseDetail, next_follow_up: "2027-01-02" };
    const calls = await mock(page, {
      ["GET " + casePath]: route => envelope(route, writes > 1 ? next : caseDetail),
      ["POST " + casePath + "/follow-up"]: route => ++writes === 1 ? failure(route, 503, "STORAGE_UNAVAILABLE") : envelope(route, next),
    });
    await openCase(page);
    await input(page, "Case note").fill("Follow up on documents");
    await input(page, "Follow-up date (YYYY-MM-DD)").fill("2027-01-02");
    await button(page, "Documents were requested").click();
    await button(page, "Save note or follow-up").click();
    await button(page, "Retry").click();
    await expect(page.getByText("2027-01-02", { exact: true })).toBeVisible();
    const [first, second] = calls.matching("POST", casePath + "/follow-up");
    expect(json(second!)).toEqual({ note: "Follow up on documents", follow_up_date: "2027-01-02", documents_requested: true });
    expect(second!.headers["idempotency-key"]).toBe(first!.headers["idempotency-key"]);
  });

  test("44. real case evidence attaches by ID and opens its private metadata", async ({ page }) => {
    let attached = false;
    const next = { ...caseDetail, evidence_ids: [ids.evidence] };
    const calls = await mock(page, {
      ["GET " + casePath]: route => envelope(route, attached ? next : caseDetail),
      ["POST " + casePath + "/evidence"]: route => { attached = true; return envelope(route, next); },
    });
    await openCase(page);
    await button(page, evidence.title!).click();
    await button(page, "Attach selected evidence").click();
    await expect.poll(() => calls.matching("GET", casePath).length).toBe(2);
    await button(page, evidence.title!).click();
    await expect(page.getByRole("heading", { name: "Evidence details" })).toBeVisible();
    expect(json(calls.last("POST", casePath + "/evidence"))).toEqual({ evidence_id: ids.evidence });
  });

  test("45. resolution is an explicit internal write and never changes external status", async ({ page }) => {
    let saved = false;
    const next = { ...caseDetail, internal_status: "resolved", resolution: "Fictional resolution." };
    const calls = await mock(page, {
      ["GET " + casePath]: route => envelope(route, saved ? next : caseDetail),
      ["POST " + casePath + "/status"]: route => { saved = true; return envelope(route, next); },
    });
    await openCase(page);
    await button(page, "Resolved").click();
    await input(page, "Resolution details").fill("Fictional resolution.");
    expect(calls.matching("POST", casePath + "/status")).toHaveLength(0);
    await button(page, "Save internal status").click();
    await expect(page.getByText("Fictional resolution.", { exact: true })).toBeVisible();
    await expect(page.getByText("Not submitted", { exact: true })).toBeVisible();
    expect(json(calls.last("POST", casePath + "/status"))).toEqual({ status: "resolved", resolution: "Fictional resolution." });
  });

  test("46. authority update is worker reported and requires a note", async ({ page }) => {
    let saved = false;
    const start = { ...caseDetail, external_status: "submission_confirmed", external_status_source: "user" };
    const next = { ...start, external_status: "under_review" };
    const calls = await mock(page, {
      ["GET " + casePath]: route => envelope(route, saved ? next : start),
      ["POST " + casePath + "/external"]: route => { saved = true; return envelope(route, next); },
    });
    await openCase(page);
    await expect(button(page, "Record authority update")).toBeDisabled();
    await input(page, "Authority update note").fill("Fictional reply received");
    await button(page, "Record authority update").click();
    await expect(page.getByText("Under review", { exact: true }).first()).toBeVisible();
    expect(json(calls.last("POST", casePath + "/external"))).toEqual({ status: "under_review", note: "Fictional reply received" });
  });

  test("47. linked complaint opens the owned complaint and closed cases expose no state write", async ({ page }) => {
    const calls = await mock(page, { ["GET " + casePath]: route => envelope(route, { ...caseDetail, internal_status: "closed" }) });
    await openCase(page);
    await button(page, "Open linked complaint").click();
    await expect(page.getByRole("heading", { name: "Current complaint" })).toBeVisible();
    await expect(button(page, "Save internal status")).toHaveCount(0);
    await expect(button(page, "Attach selected evidence")).toHaveCount(0);
    expect(calls.matching("GET", complaintPath)).toHaveLength(1);
  });

  test("48. case report downloads a private PDF using the worker's supported document language", async ({ page }) => {
    const calls = await mock(page, { ["GET " + casePath + "/report"]: route => route.fulfill({ contentType: "application/pdf", body: mockPdf }) });
    await go(page, "cases", { case: ids.case, language: "pa" });
    const pending = page.waitForEvent("download");
    await button(page, "کیس رپورٹ ڈاؤن لوڈ کرو").click();
    expect((await pending).suggestedFilename()).toBe("haqmera-case.pdf");
    expect(calls.last("GET", casePath + "/report").url.searchParams.get("language")).toBe("ur");
  });

  test("49. case removal waits for explicit confirmation and refreshes the list after success", async ({ page }) => {
    let deleted = false;
    const calls = await mock(page, {
      "GET /cases": route => envelope(route, deleted ? [] : [caseDetail]),
      ["DELETE " + casePath]: route => { deleted = true; return envelope(route, null); },
    });
    await openCase(page);
    await button(page, "Remove case").click();
    expect(calls.matching("DELETE", casePath)).toHaveLength(0);
    await button(page, "Delete case").click();
    await expect(page.getByText("No cases in this view.")).toBeVisible();
    expect(calls.matching("DELETE", casePath)).toHaveLength(1);
  });
});

test.describe("HaqMera Maps", () => {
  const path = "/places/help-nearby";

  test("50. first lookup relies on allowed profile district and never prompts for geolocation", async ({ page }) => {
    const calls = await mock(page);
    await page.addInitScript(() => {
      navigator.geolocation.getCurrentPosition = () => { document.documentElement.dataset.geoRequested = "yes"; };
    });
    await go(page, "maps");
    await expect(button(page, office.name)).toBeVisible();
    const request = calls.last("GET", path);
    expect(request.headers["x-haqmera-location"]).toBeUndefined();
    expect(request.headers["x-haqmera-district"]).toBeUndefined();
    await expect(page.locator("html")).not.toHaveAttribute("data-geo-requested", "yes");
  });

  test("51. Shahmukhi district is encoded in headers instead of the request URL", async ({ page }) => {
    const calls = await mock(page);
    await go(page, "maps", { language: "pa" });
    await button(page, "ضلع چنو").click();
    await input(page, "ضلع").fill("نمونہ ضلع");
    await button(page, "نیڑے مدد لبھو").click();
    await expect.poll(() => calls.last("GET", path).headers["x-haqmera-district"]).toBe(encodeURIComponent("نمونہ ضلع"));
    const request = calls.last("GET", path);
    expect(request.url.searchParams.has("district")).toBe(false);
    expect(request.url.searchParams.get("language")).toBe("pa");
    await expect(page.getByRole("heading", { name: "حق میرا نقشہ" })).toBeVisible();
  });

  test("52. all documented service kinds can be filtered", async ({ page }) => {
    const calls = await mock(page);
    await go(page, "maps");
    for (const [label, kind] of [["Labour", "labour"], ["Legal aid", "legal_aid"], ["Workers welfare", "workers_welfare"],
      ["Harassment", "harassment"], ["Mines", "mines"], ["Social security", "social_security"], ["Pension", "pension"]]) {
      await button(page, "Choose district").click();
      await button(page, label!).click();
      await button(page, "Search nearby").click();
      await expect.poll(() => calls.last("GET", path).url.searchParams.get("kind")).toBe(kind);
      await expect(button(page, office.name)).toBeVisible();
    }
  });

  test("53. no verified office displays the API message and only sourced emergency entries", async ({ page }) => {
    await mock(page, { ["GET " + path]: route => envelope(route, { status: "no_verified_offices", message: "Fixture: no office in this district.", offices: [],
      emergency: [
        { label: "Fixture emergency", number: "5550101", source_url: "https://example.com/emergency", verification_status: "verified", jurisdiction: "Fixture" },
        { label: "Unverified emergency", number: "5550102", source_url: "https://example.com/other", verification_status: "unverified", jurisdiction: "Fixture" },
      ],
    }) });
    await go(page, "maps");
    await expect(page.getByText("Fixture: no office in this district.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Fixture emergency · 5550101" })).toBeVisible();
    await expect(page.getByText("Unverified emergency")).toHaveCount(0);
  });

  test("54. details display verified contact, address, and source provenance", async ({ page }) => {
    await mock(page);
    await go(page, "maps");
    await button(page, office.name).click();
    await expect(page.getByRole("dialog").getByText(office.address)).toBeVisible();
    await expect(page.getByRole("link", { name: office.phone! })).toBeVisible();
    await expect(page.getByRole("link", { name: "Phone source" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Source", exact: true })).toBeVisible();
  });

  test("55. unverified offices are hidden and verified offices with no phone stay honest", async ({ page }) => {
    await mock(page, { ["GET " + path]: route => envelope(route, { ...nearby, offices: [
      { ...office, phone: null, phone_source_url: null }, { ...office, id: "hidden", name: "Unverified fixture", verification_status: "unverified" },
    ] }) });
    await go(page, "maps");
    await button(page, office.name).click();
    await expect(page.getByText("No verified phone listed.")).toBeVisible();
    await expect(button(page, "Unverified fixture")).toHaveCount(0);
  });

  test("56. directions and map search links contain only the public destination", async ({ page }) => {
    await mock(page);
    await page.addInitScript(() => {
      window.open = (url?: string | URL) => { document.documentElement.dataset.openedLink = String(url); return null; };
    });
    await go(page, "maps");
    await button(page, office.name).click();
    await page.getByRole("link", { name: "Get directions" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-opened-link", "https://www.google.com/maps/dir/?api=1&destination=Test+Office&destination_place_id=test-place");
    await page.getByRole("link", { name: "Open in Google Maps" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-opened-link", "https://www.google.com/maps/search/?api=1&query=Test+Office&query_place_id=test-place");
  });

  test("57. denial keeps district search available and sends no coordinates", async ({ page }) => {
    const calls = await mock(page);
    await page.addInitScript(() => {
      navigator.geolocation.getCurrentPosition = (_, denied) => denied?.({ code: 1 } as GeolocationPositionError);
    });
    await go(page, "maps");
    await button(page, "Use My Location").click();
    await button(page, "Use approximate location once").click();
    await expect(page.getByText("Location is unavailable. Search by district or try again.")).toBeVisible();
    await input(page, "District").fill("Test district");
    await button(page, "Search nearby").click();
    await expect.poll(() => calls.last("GET", path).headers["x-haqmera-district"]).toBe("Test%20district");
    expect(calls.matching("GET", path).every(call => !call.headers["x-haqmera-location"])).toBe(true);
  });

  test("58. one-time location rounds both coordinates and requires new consent for a subsequent geo lookup", async ({ page }) => {
    const calls = await mock(page);
    await page.addInitScript(() => {
      navigator.geolocation.getCurrentPosition = success => success({ coords: { latitude: 1.23456, longitude: -2.34567 } } as GeolocationPosition);
    });
    await go(page, "maps");
    await button(page, "Use My Location").click();
    await button(page, "Use approximate location once").click();
    await expect.poll(() => calls.last("GET", path).headers["x-haqmera-location"]).toBe("1.23,-2.35");
    const geo = calls.last("GET", path);
    expect(geo.headers["x-haqmera-location-consent"]).toBe("yes");
    expect(geo.url.searchParams.toString()).not.toContain("1.23");
    await button(page, "Choose district").click();
    await button(page, "Search nearby").click();
    await expect.poll(() => calls.last("GET", path).headers["x-haqmera-location"]).toBeUndefined();
  });

  test("59. a failed one-time location attempt retries using district only", async ({ page }) => {
    const calls = await mock(page, { ["GET " + path]: (route, call) => call.headers["x-haqmera-location"] ?
      failure(route, 503, "INTERNAL_ERROR") : envelope(route, nearby) });
    await page.addInitScript(() => {
      navigator.geolocation.getCurrentPosition = success => success({ coords: { latitude: 1.23456, longitude: -2.34567 } } as GeolocationPosition);
    });
    await go(page, "maps");
    await button(page, "Choose district").click();
    await input(page, "District").fill("Test district");
    await button(page, "Use approximate location once").click();
    await button(page, "Retry").click();
    await expect(button(page, office.name)).toBeVisible();
    expect(calls.last("GET", path).headers["x-haqmera-location-consent"]).toBeUndefined();
    expect(calls.last("GET", path).headers["x-haqmera-district"]).toBe("Test%20district");
  });

  test("60. backend route fallback message and driving estimates are displayed only when supplied", async ({ page }) => {
    await mock(page, { ["GET " + path]: route => envelope(route, { ...nearby,
      status: "routes_unavailable", message: "Fixture: showing district results.", maps_attribution: "Google Maps",
      offices: [{ ...office, distance_label: "4.2 km", travel_time_seconds: 251 }],
    }) });
    await go(page, "maps");
    await expect(page.getByText("Fixture: showing district results.")).toBeVisible();
    await expect(page.getByText("Google Maps", { exact: true })).toBeVisible();
    await button(page, office.name).click();
    await expect(page.getByRole("dialog").getByText("4.2 km", { exact: true })).toBeVisible();
    await expect(page.getByText("5", { exact: true })).toBeVisible();
  });
});

test("61. a signed vault URL opens on explicit click without adding the API bearer", async ({ page, context }) => {
  const link = "https://storage.googleapis.com/fictional-bucket/test.txt?signature=fixture";
  const calls = await mock(page, {
    ["GET " + evidencePath + "/url"]: route => envelope(route, { url: link, expires_in: 60 }),
  });
  await context.route("https://storage.googleapis.com/**", async route => {
    expect(route.request().headers().authorization).toBeUndefined();
    await route.fulfill({ contentType: "text/plain", body: "Fictional private evidence" });
  });
  await openEvidence(page);
  await button(page, "Download evidence").click();
  const opened = context.waitForEvent("page");
  await button(page, "Open temporary download").click();
  await expect((await opened).locator("body")).toContainText("Fictional private evidence");
  expect(calls.matching("GET", evidencePath + "/download")).toHaveLength(0);
});

test("62. speech capture is explicit and a returned transcript stays editable before investigation", async ({ page }) => {
  const calls = await mock(page, {
    "POST /voice/session": route => envelope(route, { session_id: "speech-session-test" }),
    "POST /voice/transcribe": route => envelope(route, { status: "ok", text: "Review this fictional transcript." }),
  });
  await page.addInitScript(() => {
    class MockRecorder {
      state = "inactive";
      static isTypeSupported() { return true; }
      ondataavailable?: (event: { data: Blob }) => void;
      onstop?: () => void;
      start() { this.state = "recording"; }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["fixture"], { type: "audio/webm" }) });
        this.onstop?.();
      }
    }
    Object.defineProperty(window, "MediaRecorder", { value: MockRecorder });
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: async () => ({ getTracks: () => [{ stop() {} }] }),
    });
  });
  await enterPeriod(page);
  expect(calls.matching("POST", "/voice/session")).toHaveLength(0);
  await button(page, "Record with microphone").click();
  await button(page, "Stop recording").click();
  const account = input(page, "Your account of what happened");
  await expect(account).toHaveValue("Review this fictional transcript.");
  await account.fill("Edited fictional statement.");
  await expect(account).toHaveValue("Edited fictional statement.");
  expect(calls.matching("POST", "/complaints/investigate")).toHaveLength(0);
  expect(calls.last("POST", "/voice/transcribe").body).toContain("speech-session-test");
});
