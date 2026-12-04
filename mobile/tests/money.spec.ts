import { expect, test, type Page, type Route } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";

const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
const monthStart = today.slice(0, 7) + "-01";
const visibleDate = (date: string) =>
  new Intl.DateTimeFormat("en-PK", { timeZone: "Asia/Karachi", dateStyle: "medium" }).format(new Date(date + "T12:00:00Z"));
const job = { employment_id: "job-fictional1", occupation: "Fixture Tailor", district: "Fictional District", province: "punjab", is_primary: true, status: "active", version: 2 };
const otherJob = { ...job, employment_id: "job-fictional2", occupation: "Fixture Packer", is_primary: false };
const profile = { display_name: "Fixture Worker", version: 6, consents: { store_profile_details: true, store_employment_details: true, store_wage_records: true } };
const prefs = { language: "en", script: "native", language_confirmed: true, assistant_voice: "female", accessibility_mode: "standard", text_size: "normal", voice_first: true, quiet_mode: false, auto_greeting: false, greeting_frequency: "once_per_day", listening_timeout_seconds: 8 };
const locationFor = (language: string) => ({ language, script: "native", direction: language === "en" ? "ltr" : "rtl", font_hint: language === "en" ? "latin" : "nastaliq" });
const preferenceView = (preferences = prefs) => ({ preferences, localisation: locationFor(preferences.language) });
const voice = { preferences: prefs, active_voice: { name: "Fixture Voice" }, spoken_greeting_opt_in: false, autoplay: false, speaking_rate: 0.95 };
const payment = { record_id: "payment-fixture", kind: "payment", employment_id: job.employment_id, payment_date: today, amount_pkr: "713.25", version: 1, status: "active", evidence_ids: [] };
const workday = { record_id: "workday-fixture", kind: "work_day", employment_id: job.employment_id, work_date: today, hours_worked: "9", overtime_hours: "1", version: 1, status: "active", evidence_ids: [] };
const ledger = { expected_pkr: "905.00", received_pkr: "713.25", outstanding_pkr: "191.75", days_worked: 1, hours_worked: "9", overtime_hours: "1", advances_pkr: "0.00", deductions_pkr: "2.00", status: "complete", missing_inputs: [], days: [{ work_date: today, hours: "9", overtime_hours: "1", worked: true }], record_ids: [payment.record_id, workday.record_id] };
const analysis = { totals: ledger, series: [], has_records: true, missing_inputs: [], status: "complete" };
const alert = { alert_id: "alert-fixture", title: "Fixture pay alert", message: "Review the recorded payment.", amount_pkr: "191.75", status: "active", classification: "contractual_shortfall", record_ids: [payment.record_id] };
const citation = { source_id: "source-fictional", title: "Fixture Gazette", jurisdiction: "punjab", section_ref: "Section 9", effective_date: "2026-01-01", last_verified: "2026-01-03", official_url: "https://example.com/fixture-gazette", verification_status: "verified" };
const resource = { authority_id: "authority-fixture", name: "Fixture Worker Service", name_ur: "فرضی ادارہ", jurisdiction: "punjab", verification_status: "verified", portal_url: "https://example.com/fixture-support", last_verified: "2026-01-03" };
const report = { report_id: "report-fixture", kind: "monthly_earnings", employment_id: job.employment_id, start: monthStart, end: today, format: "pdf" };
const receipt = { evidence_id: "evidence-fixture", title: "Fixture receipt", content_type: "application/pdf", created_at: today + "T12:00:00Z" };
const extract = { payment: { amount_pkr: "715.00", payment_date: today, period_from: null, period_to: null, confidence: "low", warnings: ["Amount needs review."] }, model_calls: 1 };
const contract = { contract_id: "contract-fixture", employment_id: job.employment_id, status: "draft", current_version: 1, versions: [{ version: 1, language: "en", fields: { worker_name: "Fixture Worker", employer_name: "Fixture Workshop", job_title: "Helper", work_location: "Fixture Site", rate_pkr: "900.00", pay_arrangement: "daily", payment_schedule: "Daily", start_date: today } }] };
const tour = { state: "not_started", current_index: 0, steps: [{ index: 0, title: "Tour step one", text: "Fixture guide one." }, { index: 1, title: "Tour step two", text: "Fixture guide two." }] };
const assessment = { assessment_id: "assessment-fixture", concerns: [{ concern_id: "concern-fixture", basis: "contractual", message_key: "fixture", amount_pkr: "191.75", citations: [] }], missing: ["terms"], next_actions: [], citations: [], concern_text: { fixture: "Fixture contractual finding." }, missing_text: { terms: "Some agreement inputs are missing." }, next_action_text: {} };
const emptyPage = { items: [], next_cursor: null };
const emptyOffset = { items: [], next_offset: null };

type Call = { path: string; method: string; headers: Record<string, string>; query: URLSearchParams; body: Record<string, unknown> | string | null };
type Handler = (call: Call, route: Route) => unknown;
function ok(route: Route, data: unknown, headers?: Record<string, string>, status = 200) {
  return route.fulfill({ status, headers, json: { ok: true, data, error: null, request_id: "fixture-request", schema_version: "1.0" } });
}
function fail(route: Route, status = 503, code = "STORAGE_UNAVAILABLE") {
  return route.fulfill({ status, json: { ok: false, data: null, error: { code, message: "Fixture service error.", retryable: status >= 500 }, request_id: "fixture-request", schema_version: "1.0" } });
}
const btn = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const input = (page: Page, name: string) => page.getByRole("textbox", { name, exact: true });
const switchFor = (page: Page, name: string) => page.getByRole("switch", { name, exact: true });
const find = (calls: Call[], method: string, path: string) => calls.filter((call) => call.method === method && call.path === path);
const exact = (page: Page, text: string) => page.getByText(text, { exact: true });
const noWrite = (calls: Call[], path: string) => expect(calls.filter((call) => call.path === path && call.method !== "GET")).toHaveLength(0);

async function open(page: Page, screen: "diary" | "rights" | "settings", overrides: Record<string, Handler> = {}, language = "en") {
  const calls: Call[] = [];
  await page.addInitScript(({ expiresAt }) => {
    if (localStorage.getItem("money-test-seeded")) return;
    localStorage.setItem("money-test-seeded", "1");
    localStorage.setItem("haqmera.auth.v1", JSON.stringify({ uid: "fictional-test-uid", email: "fixture@example.com", idToken: "fixture.test.token", refreshToken: "fixture-refresh", expiresAt }));
  }, { expiresAt: Date.now() + 3_600_000 });
  const base: Record<string, unknown> = {
    "GET /onboarding/status": { status: "completed", step: "review", localisation: locationFor(language) },
    "GET /preferences": preferenceView({ ...prefs, language }),
    "GET /profile": profile,
    "GET /employment": [job],
    "GET /voice/preferences": voice,
    "POST /assistant/greeting": { reason: "ok", speak: false, text: "Fixture greeting.", recommendations: [] },
    "GET /diary/records": [payment, workday],
    "GET /attendance": [workday],
    [`GET /diary/records/${payment.record_id}`]: payment,
    "GET /wages/analysis": analysis,
    "GET /wages/discrepancies": { ledger, findings: [] },
    "GET /wages/summary": { total_received_pkr: "0.00", entry_count: 0 },
    "GET /alerts": [],
    [`GET /alerts/${alert.alert_id}`]: alert,
    "GET /reports": emptyPage,
    "GET /evidence": emptyPage,
    "POST /sessions": { session_id: "session-fixture" },
    "GET /rights/sources": emptyOffset,
    "GET /rights/minimum-wage": null,
    "GET /rights/check": assessment,
    "GET /protection/resources": emptyOffset,
    "GET /contracts": [contract],
    [`GET /contracts/${contract.contract_id}`]: contract,
    "GET /assistant/tour": tour,
  };
  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.slice("/api/v1".length);
    const raw = req.postData();
    const body = raw && req.headers()["content-type"]?.includes("application/json") ? JSON.parse(raw) : raw;
    const call = { method: req.method(), path, query: url.searchParams, headers: req.headers(), body };
    calls.push(call);
    const key = `${call.method} ${path}`;
    if (overrides[key]) await overrides[key](call, route);
    else if (key in base) await ok(route, base[key], key === "GET /onboarding/status" ? { ETag: '"1"' } : undefined);
    else await fail(route, 404, "NOT_FOUND");
  });
  await page.goto(`/?screen=${screen}&lang=${language}`);
  return calls;
}

async function paymentReview(page: Page, amount = "813.45") {
  await btn(page, "Add Payment").click();
  await input(page, "Amount (PKR)").fill(amount);
  await btn(page, "Review Record").click();
  await expect(btn(page, "Confirm Record")).toBeVisible();
}

test.describe("HaqDiary", () => {
  test("renders banked values from the authenticated ledger", async ({ page }) => {
    const calls = await open(page, "diary");
    await expect(page.getByText(/Rs 905\b/)).toBeVisible();
    await expect(page.getByText(/191\.75/)).toBeVisible();
    expect(find(calls, "GET", "/wages/analysis")[0]?.headers.authorization).toBe("Bearer fixture.test.token");
    await expect(exact(page, "Rashid Ali")).toHaveCount(0);
  });

  test("shows an empty state without manufacturing zero wages", async ({ page }) => {
    await open(page, "diary", { "GET /wages/analysis": (_, route) => ok(route, { ...analysis, has_records: false }), "GET /diary/records": (_, route) => ok(route, []) });
    await expect(exact(page, "No ledger data for this period.")).toBeVisible();
    await expect(exact(page, "No records for this period.")).toBeVisible();
    await expect(page.getByText(/0\.00 PKR/)).toHaveCount(0);
  });

  test("preserves null expected and outstanding amounts for incomplete periods", async ({ page }) => {
    await open(page, "diary", { "GET /wages/analysis": (_, route) => ok(route, { ...analysis, missing_inputs: ["contract_terms"], totals: { ...ledger, expected_pkr: null, outstanding_pkr: null, status: "incomplete" } }) });
    await expect(exact(page, "Some inputs are missing. A complete balance is unavailable.")).toBeVisible();
    await expect(exact(page, "—")).toHaveCount(2);
    await expect(page.getByText(/713\.25/).first()).toBeVisible();
  });

  test("shows loading while an analysis read is in flight", async ({ page }) => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    await open(page, "diary", { "GET /wages/analysis": async (_, route) => { await gate; await ok(route, analysis); } });
    try { await expect(exact(page, "Loading…")).toBeVisible(); } finally { release(); }
    await expect(page.getByText(/Rs 905\b/)).toBeVisible();
  });

  test("retries a failed ledger read", async ({ page }) => {
    let attempts = 0;
    await open(page, "diary", { "GET /wages/analysis": (_, route) => attempts++ ? ok(route, analysis) : fail(route) });
    await expect(page.getByRole("alert")).toHaveText("Unavailable. Please try again.");
    await btn(page, "Retry").click();
    await expect(page.getByText(/Rs 905\b/)).toBeVisible();
    expect(attempts).toBe(2);
  });

  test("filters analysis and records by a selected job", async ({ page }) => {
    const calls = await open(page, "diary", { "GET /employment": (_, route) => ok(route, [job, otherJob]) });
    await btn(page, otherJob.occupation).click();
    for (const path of ["/wages/analysis", "/diary/records"]) {
      await expect.poll(() => find(calls, "GET", path).at(-1)?.query.get("employment_id")).toBe(otherJob.employment_id);
    }
  });

  test("uses the selected month’s inclusive Pakistan date range", async ({ page }) => {
    const calls = await open(page, "diary");
    await btn(page, "Choose month").click();
    await input(page, "Month (YYYY-MM)").fill("2025-02");
    await btn(page, "Confirm").click();
    await expect.poll(() => find(calls, "GET", "/wages/analysis").at(-1)?.query.get("end")).toBe("2025-02-28");
    expect(find(calls, "GET", "/wages/analysis").at(-1)?.query.get("start")).toBe("2025-02-01");
  });

  test("rejects future month selections before fetching", async ({ page }) => {
    const calls = await open(page, "diary");
    await btn(page, "Choose month").click();
    await input(page, "Month (YYYY-MM)").fill("2099-01");
    await btn(page, "Confirm").click();
    await expect(page.getByRole("alert")).toHaveText("Check the values and try again.");
    expect(find(calls, "GET", "/wages/analysis").some((call) => call.query.get("start") === "2099-01-01")).toBe(false);
  });

  test("renders ledger attendance and overtime", async ({ page }) => {
    await open(page, "diary");
    await btn(page, "Attendance").click();
    await expect(exact(page, "Overtime hours")).toBeVisible();
    await expect(exact(page, "9")).toBeVisible();
    await expect(btn(page, "Add Attendance")).toBeVisible();
  });

  test("keeps legacy wage entries distinct from ledger and displays discrepancy findings", async ({ page }) => {
    await open(page, "diary", { "GET /wages/discrepancies": (_, route) => ok(route, { ledger, findings: [alert] }), "GET /wages/summary": (_, route) => ok(route, { total_received_pkr: "67.45", entry_count: 1 }) });
    await btn(page, "Monthly Earnings").click();
    await expect(exact(page, "Older wage entries for all jobs")).toBeVisible();
    await expect(page.getByText(/67\.45/)).toBeVisible();
    await expect(btn(page, alert.title)).toBeVisible();
  });

  test("paginates record history with the response cursor", async ({ page }) => {
    const calls = await open(page, "diary", { "GET /diary/records": ({ query }, route) => query.has("cursor") ? ok(route, [workday]) : ok(route, [payment], { "X-Next-Cursor": "next-fixture" }) });
    await btn(page, "View All").first().click();
    await btn(page, "Load more").click();
    await expect(exact(page, "Work day")).toBeVisible();
    expect(find(calls, "GET", "/diary/records").at(-1)?.query.get("cursor")).toBe("next-fixture");
  });

  test("previews before creating a partial payment with coverage", async ({ page }) => {
    const calls = await open(page, "diary", { "POST /diary/records": (_, route) => ok(route, { ...payment, amount_pkr: "803.20" }, undefined, 201) });
    await btn(page, "Add Payment").click();
    await input(page, "Amount (PKR)").fill("803.20");
    await btn(page, "Partial payment").click();
    await btn(page, "Bank").click();
    await input(page, "Coverage start").fill(monthStart);
    await input(page, "Coverage end").fill(today);
    await btn(page, "Review Record").click();
    noWrite(calls, "/diary/records");
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    const write = find(calls, "POST", "/diary/records")[0]!;
    expect(write.headers["idempotency-key"]).toBeTruthy();
    expect(write.body).toMatchObject({ kind: "payment", amount_pkr: "803.20", payment_type: "partial", payment_method: "bank", covers_from: monthStart, covers_to: today });
    await expect.poll(() => find(calls, "GET", "/wages/analysis").length).toBeGreaterThan(1);
  });

  test("retries the same payment payload with the same idempotency key", async ({ page }) => {
    let attempts = 0;
    const calls = await open(page, "diary", { "POST /diary/records": (_, route) => attempts++ ? ok(route, payment) : fail(route) });
    await paymentReview(page);
    await btn(page, "Confirm Record").click();
    await btn(page, "Retry").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    const [first, replay] = find(calls, "POST", "/diary/records");
    expect(replay?.headers["idempotency-key"]).toBe(first?.headers["idempotency-key"]);
    expect(replay?.body).toEqual(first?.body);
  });

  test("uses a fresh key when correcting the attempted create payload", async ({ page }) => {
    let attempts = 0;
    const calls = await open(page, "diary", { "POST /diary/records": (_, route) => attempts++ ? ok(route, payment) : fail(route, 422, "VALIDATION_ERROR") });
    await paymentReview(page);
    await btn(page, "Confirm Record").click();
    await expect(page.getByRole("alert")).toBeVisible();
    await btn(page, "Edit Record").last().click();
    await input(page, "Amount (PKR)").fill("916.00");
    await btn(page, "Review Record").click();
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    const [first, second] = find(calls, "POST", "/diary/records");
    expect(second?.headers["idempotency-key"]).not.toBe(first?.headers["idempotency-key"]);
  });

  test("blocks invalid PKR input before requesting a write", async ({ page }) => {
    const calls = await open(page, "diary");
    await btn(page, "Add Payment").click();
    await input(page, "Amount (PKR)").fill("-1");
    await btn(page, "Review Record").click();
    await expect(page.getByRole("alert")).toContainText("Check the values");
    noWrite(calls, "/diary/records");
  });

  test("shows consent-required errors without claiming a save", async ({ page }) => {
    await open(page, "diary", { "POST /diary/records": (_, route) => fail(route, 403, "CONSENT_REQUIRED") });
    await paymentReview(page);
    await btn(page, "Confirm Record").click();
    await expect(page.getByRole("alert")).toHaveText("Allow the required consent in Privacy & Quiet Mode.");
    await expect(btn(page, "Confirm Record")).toBeVisible();
  });

  test("creates attendance with overtime and no client-computed wages", async ({ page }) => {
    const calls = await open(page, "diary", { "POST /diary/records": (_, route) => ok(route, workday, undefined, 201) });
    await btn(page, "Attendance").click();
    await btn(page, "Add Attendance").click();
    await input(page, "Hours worked").fill("9");
    await input(page, "Overtime hours").fill("1.5");
    await btn(page, "Review Record").click();
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    const body = find(calls, "POST", "/diary/records")[0]?.body;
    expect(body).toMatchObject({ kind: "work_day", hours_worked: "9", overtime_hours: "1.5" });
    expect(body).not.toHaveProperty("amount_pkr");
  });

  test("records authorized deductions separately from cash receipts", async ({ page }) => {
    const calls = await open(page, "diary", { "POST /diary/records": (_, route) => ok(route, { ...workday, kind: "deduction" }, undefined, 201) });
    await btn(page, "Add Payment").click();
    await btn(page, "Deduction").click();
    await input(page, "Amount (PKR)").fill("25");
    await input(page, "Deduction reason").fill("Fixture deduction");
    await switchFor(page, "Authorized deduction").click();
    await btn(page, "Review Record").click();
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    expect(find(calls, "POST", "/diary/records")[0]?.body).toMatchObject({ kind: "deduction", deduction_authorized: true, deduction_reason: "Fixture deduction" });
  });

  test("edits a record using the owned record’s version", async ({ page }) => {
    const path = `/diary/records/${payment.record_id}`;
    const calls = await open(page, "diary", { [`PATCH ${path}`]: (_, route) => ok(route, { ...payment, version: 2 }) });
    await btn(page, `Edit Record ${visibleDate(today)}`).first().click();
    await expect(input(page, "Amount (PKR)")).toHaveValue(payment.amount_pkr);
    await input(page, "Amount (PKR)").fill("730");
    await btn(page, "Review Record").click();
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    expect(find(calls, "PATCH", path)[0]?.body).toMatchObject({ base_version: 1, amount_pkr: "730" });
  });

  test("reloads the current record on conflict before offering a new review", async ({ page }) => {
    let read = 0;
    const path = `/diary/records/${payment.record_id}`;
    await open(page, "diary", {
      [`GET ${path}`]: (_, route) => ok(route, read++ ? { ...payment, version: 2, amount_pkr: "805" } : payment),
      [`PATCH ${path}`]: (_, route) => fail(route, 409, "CONFLICT"),
    });
    await btn(page, `Edit Record ${visibleDate(today)}`).first().click();
    await input(page, "Amount (PKR)").fill("720");
    await btn(page, "Review Record").click();
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toBeDisabled();
    await btn(page, "Reload latest").click();
    await expect(input(page, "Amount (PKR)")).toHaveValue("805");
  });

  test("deletes the exact record version only after confirmation", async ({ page }) => {
    const path = `/diary/records/${payment.record_id}`;
    const calls = await open(page, "diary", { [`DELETE ${path}`]: (_, route) => ok(route, { ...payment, status: "deleted", version: 2 }) });
    await btn(page, `Edit Record ${visibleDate(today)}`).first().click();
    await btn(page, "Delete Record").click();
    noWrite(calls, path);
    await btn(page, "Confirm record deletion").click();
    await expect(btn(page, "Confirm record deletion")).toHaveCount(0);
    expect(find(calls, "DELETE", path)[0]?.body).toEqual({ base_version: 1 });
  });

  test("tombstoned records have no editable actions", async ({ page }) => {
    await open(page, "diary", { [`GET /diary/records/${payment.record_id}`]: (_, route) => ok(route, { ...payment, status: "deleted", version: 2 }) });
    await btn(page, `Edit Record ${visibleDate(today)}`).first().click();
    await expect(exact(page, "This record has been deleted.")).toBeVisible();
    await expect(btn(page, "Delete Record")).toHaveCount(0);
  });

  test("marks and dismisses a wage alert through distinct requests", async ({ page }) => {
    const path = `/alerts/${alert.alert_id}`;
    const calls = await open(page, "diary", {
      "GET /alerts": (_, route) => ok(route, [alert]),
      [`POST ${path}/read`]: (_, route) => ok(route, { ...alert, status: "read" }),
      [`POST ${path}/dismiss`]: (_, route) => ok(route, { ...alert, status: "dismissed" }),
    });
    await btn(page, alert.title).click();
    await expect(exact(page, alert.message)).toBeVisible();
    await btn(page, "Mark read").click();
    await expect(btn(page, "Mark read")).toHaveCount(0);
    await btn(page, "Dismiss alert").click();
    await expect(btn(page, "Dismiss alert")).toHaveCount(0);
    expect(find(calls, "POST", path + "/read")).toHaveLength(1);
    expect(find(calls, "POST", path + "/dismiss")).toHaveLength(1);
  });

  test("generates and downloads an authenticated PDF report", async ({ page }) => {
    const path = `/reports/${report.report_id}/download`;
    const calls = await open(page, "diary", { "POST /reports/wages": (_, route) => ok(route, report, undefined, 201), [`GET ${path}`]: (_, route) => route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4 Fixture" }) });
    await btn(page, "Download Report").click();
    await btn(page, "Generate report").click();
    const downloaded = page.waitForEvent("download");
    await btn(page, "Download PDF").click();
    expect((await downloaded).suggestedFilename()).toBe(`haqmera-monthly_earnings-${monthStart}.pdf`);
    expect(find(calls, "POST", "/reports/wages")[0]?.body).toMatchObject({ include_worker_name: false, kind: "monthly_earnings" });
    expect(find(calls, "GET", path)[0]?.headers.authorization).toBe("Bearer fixture.test.token");
  });

  test("creates an attendance CSV and includes worker name only by option", async ({ page }) => {
    const calls = await open(page, "diary", { "POST /reports/attendance": (_, route) => ok(route, { ...report, format: "csv", kind: "attendance" }, undefined, 201) });
    await btn(page, "Download Report").click();
    await btn(page, "Attendance").last().click();
    await btn(page, "CSV").click();
    await switchFor(page, "Include my name").click();
    await btn(page, "Generate report").click();
    await expect(btn(page, "Download CSV")).toBeVisible();
    const create = find(calls, "POST", "/reports/attendance")[0];
    expect(create?.query.get("format")).toBe("csv");
    expect(create?.body).toMatchObject({ include_worker_name: true });
  });

  test("rejects a report download with the wrong content type", async ({ page }) => {
    await open(page, "diary", { "GET /reports": (_, route) => ok(route, { items: [report], next_cursor: null }), [`GET /reports/${report.report_id}/download`]: (_, route) => route.fulfill({ contentType: "text/html", body: "Fixture" }) });
    await btn(page, "Download Report").click();
    await btn(page, `Download PDF · ${visibleDate(monthStart)}`).click();
    await expect(page.getByRole("alert")).toHaveText("Unavailable. Please try again.");
  });

  test("uploads only after confirmation with multipart category and a create key", async ({ page }) => {
    const calls = await open(page, "diary", { "POST /evidence": (_, route) => ok(route, receipt, undefined, 201) });
    await btn(page, "Upload Receipt").click();
    const chooser = page.waitForEvent("filechooser");
    await btn(page, "Select receipt").click();
    await (await chooser).setFiles({ name: "fixture.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\nfixture\n%%EOF") });
    noWrite(calls, "/evidence");
    await btn(page, "Upload selected receipt").click();
    await expect(exact(page, "Receipt uploaded.")).toBeVisible();
    const create = find(calls, "POST", "/evidence")[0];
    expect(create?.headers["idempotency-key"]).toBeTruthy();
    expect(create?.headers["content-type"]).toContain("multipart/form-data");
    expect(create?.body).toContain("salary_receipt");
    expect(create?.body).toContain("fixture.pdf");
  });

  test("rejects unsupported receipt media before upload", async ({ page }) => {
    const calls = await open(page, "diary");
    await btn(page, "Upload Receipt").click();
    const chooser = page.waitForEvent("filechooser");
    await btn(page, "Select receipt").click();
    await (await chooser).setFiles({ name: "fixture.txt", mimeType: "text/plain", buffer: Buffer.from("fixture") });
    await expect(page.getByRole("alert")).toHaveText("Choose a JPEG, PNG, WebP or PDF file up to 10 MB.");
    noWrite(calls, "/evidence");
  });

  test("treats receipt extraction as editable, uncommitted data until confirmed", async ({ page }) => {
    const calls = await open(page, "diary", {
      "GET /evidence": (_, route) => ok(route, { items: [receipt], next_cursor: null }),
      [`POST /evidence/${receipt.evidence_id}/extract`]: (_, route) => ok(route, extract),
      "POST /diary/records": (_, route) => ok(route, payment, undefined, 201),
    });
    await btn(page, "Upload Receipt").click();
    await btn(page, "Read payment details").click();
    await expect(exact(page, "Amount needs review.")).toBeVisible();
    await btn(page, "Use in payment draft").click();
    await expect(input(page, "Amount (PKR)")).toHaveValue("715.00");
    await input(page, "Amount (PKR)").fill("716.00");
    await btn(page, "Review Record").click();
    noWrite(calls, "/diary/records");
    await btn(page, "Confirm Record").click();
    await expect(btn(page, "Confirm Record")).toHaveCount(0);
    expect(find(calls, "POST", "/diary/records")[0]?.body).toMatchObject({ amount_pkr: "716.00", evidence_ids: [receipt.evidence_id] });
  });
});

test.describe("Worker rights", () => {
  async function ask(page: Page, question = "What applies to my work?") {
    await btn(page, "Your Employment Rights").click();
    await input(page, "Your question").fill(question);
    await btn(page, "Ask about rights").click();
  }
  const response = (claims: { kind: string; text: string; citations: (typeof citation)[] }[]) => ({
    status: "success", message: "Fixture rights response.", results: [{ status: "success", error_code: null, data: { answer: { claims, jurisdiction: "punjab", disclaimer: "Fixture disclaimer." } } }],
  });

  test("creates an owned session and distinguishes verified claims from uncertain and reported text", async ({ page }) => {
    const calls = await open(page, "rights", { "POST /rights/ask": (_, route) => ok(route, response([
      { kind: "verified_provision", text: "Fixture verified claim.", citations: [citation] },
      { kind: "user_term", text: "Fixture reported term.", citations: [] },
      { kind: "potential_concern", text: "Fixture potential concern.", citations: [] },
    ])) });
    await ask(page);
    await expect(exact(page, "Verified provision")).toBeVisible();
    await expect(exact(page, "Reported terms")).toBeVisible();
    await expect(exact(page, "Potential concern")).toBeVisible();
    await expect(exact(page, "Section 9")).toBeVisible();
    await expect(exact(page, "2026-01-03")).toBeVisible();
    await expect(exact(page, "Fixture disclaimer.")).toBeVisible();
    expect(find(calls, "POST", "/sessions")[0]?.headers["idempotency-key"]).toBeTruthy();
    expect(find(calls, "POST", "/rights/ask")[0]?.body).toMatchObject({ session_id: "session-fixture", client_language: "en", source: "text" });
  });

  test("refreshes an open rights answer in the new locale and keeps the entered question", async ({ page }) => {
    const question = "What applies to my work?";
    const calls = await open(page, "rights", {
      "PATCH /preferences": (_, route) => ok(route, preferenceView({ ...prefs, language: "pa" })),
      "POST /rights/ask": ({ body }, route) => ok(route, {
        status: "success",
        message: (body as { client_language: string }).client_language === "pa" ? "تہاڈے حقاں دا جواب۔" : "Your rights answer.",
        results: [],
      }),
    });
    await ask(page, question);
    await expect(exact(page, "Your rights answer.")).toBeVisible();
    await page.evaluate(() => {
      history.pushState(null, "", "/?screen=rights&lang=pa");
      dispatchEvent(new PopStateEvent("popstate"));
    });
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(exact(page, "Your rights answer.")).toHaveCount(0);
    await expect(exact(page, "تہاڈے حقاں دا جواب۔")).toBeVisible();
    await expect(page.getByRole("textbox")).toHaveValue(question);
    expect(find(calls, "POST", "/rights/ask").map(({ body }) => body)).toEqual([
      expect.objectContaining({ text: question, client_language: "en" }),
      expect.objectContaining({ text: question, client_language: "pa" }),
    ]);
  });

  test("downgrades a purported verified claim when the citation cannot verify it", async ({ page }) => {
    await open(page, "rights", { "POST /rights/ask": (_, route) => ok(route, response([{ kind: "verified_provision", text: "Fixture uncertain claim.", citations: [{ ...citation, verification_status: "unverified" }] }])) });
    await ask(page);
    await expect(exact(page, "Potential concern")).toBeVisible();
    await expect(exact(page, "Verified provision")).toHaveCount(0);
  });

  test("shows emergency guidance and click-to-call only from a safety response", async ({ page }) => {
    await open(page, "rights", { "POST /rights/ask": (_, route) => ok(route, { status: "success", message: "Fixture urgent guidance.", results: [{ status: "success", error_code: null, next_action: "contact_human", data: { emergency_numbers: { police: "15", rescue: "1122" } } }] }) });
    await ask(page);
    await expect(exact(page, "Urgent safety guidance")).toBeVisible();
    await expect(btn(page, "Call police")).toBeVisible();
    await expect(btn(page, "Call rescue")).toBeVisible();
  });

  test("renders structured workflow failure without an answer", async ({ page }) => {
    await open(page, "rights", { "POST /rights/ask": (_, route) => ok(route, { status: "failed", message: "Fixture workflow unavailable.", results: [{ status: "failed", error_code: "MODEL_UNAVAILABLE", data: {} }] }) });
    await ask(page);
    await expect(page.getByRole("alert")).toHaveText("Fixture workflow unavailable.");
    await expect(btn(page, "Ask about rights")).toBeEnabled();
  });

  test("uses the job jurisdiction and shows no estimate for a null verified rate", async ({ page }) => {
    const calls = await open(page, "rights");
    await btn(page, "Minimum Wage").click();
    await btn(page, "Check verified rate").click();
    await expect(exact(page, "No verified minimum wage was found for this date and jurisdiction.")).toBeVisible();
    expect(find(calls, "GET", "/rights/minimum-wage")[0]?.query.get("jurisdiction")).toBe("punjab");
  });

  test("shows the verified registry rate and its dates and citation", async ({ page }) => {
    await open(page, "rights", { "GET /rights/minimum-wage": (_, route) => ok(route, { monthly_pkr: "41234.00", hourly_pkr: null, daily_pkr: null, applies_to: "Fixture category", effective_from: "2026-01-01", effective_to: null, citation }) });
    await btn(page, "Minimum Wage").click();
    await btn(page, "Check verified rate").click();
    await expect(page.getByText(/41,234\.00/)).toBeVisible();
    await expect(exact(page, "Fixture category")).toBeVisible();
    await expect(exact(page, citation.title)).toBeVisible();
  });

  test("paginates official sources and exposes unverified metadata only on request", async ({ page }) => {
    const calls = await open(page, "rights", {
      "GET /rights/sources": ({ query }, route) => {
        if (query.get("include_unverified") === "true") return ok(route, { items: [{ ...citation, title: "Fixture unverified notice", issuing_authority: "Fixture publisher", verification_status: "unverified" }], next_offset: null });
        if (query.get("offset") === "20") return ok(route, { items: [{ ...citation, source_id: "page-2", title: "Fixture second page", issuing_authority: "Fixture publisher" }], next_offset: null });
        return ok(route, { items: [{ ...citation, issuing_authority: "Fixture publisher" }], next_offset: 20 });
      },
    });
    await btn(page, "Your Employment Rights").click();
    await btn(page, "Official sources").click();
    await expect(exact(page, citation.title)).toBeVisible();
    await expect(exact(page, "Fixture unverified notice")).toHaveCount(0);
    await btn(page, "Load more").click();
    await expect(exact(page, "Fixture second page")).toBeVisible();
    await switchFor(page, "Include unverified sources").click();
    await expect(exact(page, "Fixture unverified notice")).toBeVisible();
    await expect(exact(page, "Unverified")).toBeVisible();
    expect(find(calls, "GET", "/rights/sources").some(({ query }) => query.get("offset") === "20")).toBe(true);
  });

  test("previews contractual findings and saves only on explicit assessment action", async ({ page }) => {
    const calls = await open(page, "rights", { "POST /rights/check": (_, route) => ok(route, assessment) });
    await btn(page, "Working Hours & Overtime").click();
    await btn(page, "Preview assessment").click();
    await expect(exact(page, "Fixture contractual finding.")).toBeVisible();
    await expect(exact(page, "Some agreement inputs are missing.")).toBeVisible();
    noWrite(calls, "/rights/check");
    await btn(page, "Save assessment").click();
    await expect(exact(page, "Assessment saved.")).toBeVisible();
    expect(find(calls, "POST", "/rights/check")[0]?.headers["idempotency-key"]).toBeTruthy();
  });

  test("loads only verified protection referrals and sends explicit urgency flags", async ({ page }) => {
    const calls = await open(page, "rights", {
      "GET /protection/resources": (_, route) => ok(route, { items: [resource, { ...resource, authority_id: "unverified-resource", name: "Fixture unverified contact", verification_status: "unverified" }], next_offset: null }),
      "POST /protection/assess": (_, route) => ok(route, { urgent: true, referrals: [], question_text: {}, option_text: { urgent: "Fixture protection instruction." }, documentation_tip_text: {} }),
    });
    await btn(page, "Workplace Safety").click();
    await expect(exact(page, resource.name)).toBeVisible();
    await expect(exact(page, "Fixture unverified contact")).toHaveCount(0);
    await btn(page, "Unsafe conditions").click();
    await switchFor(page, "Immediate danger").click();
    await btn(page, "Check protection options").click();
    await expect(page.getByRole("alert")).toHaveText("Urgent safety guidance");
    await expect(exact(page, "Fixture protection instruction.")).toBeVisible();
    expect(find(calls, "POST", "/protection/assess")[0]?.body).toMatchObject({ immediate_danger: true, issues: ["unsafe_conditions"] });
  });

  test("generates a contract only after confirming a reviewed draft", async ({ page }) => {
    const calls = await open(page, "rights", { "POST /contracts/generate": (_, route) => ok(route, contract, undefined, 201) });
    await btn(page, "Create Employment Contract").click();
    await btn(page, "Create Employment Contract").last().click();
    await input(page, "Employer").fill("Fixture Workshop");
    await input(page, "Job title").fill("Helper");
    await btn(page, "Review").click();
    await expect(exact(page, "Review these details before saving.")).toBeVisible();
    noWrite(calls, "/contracts/generate");
    await btn(page, "Confirm").click();
    await expect(exact(page, "Unsigned draft")).toBeVisible();
    const create = find(calls, "POST", "/contracts/generate")[0];
    expect(create?.headers["idempotency-key"]).toBeTruthy();
    expect(create?.body).toMatchObject({ language: "en", fields: { job_title: "Helper" } });
  });

  test("sends the current contract version with an explicit edit", async ({ page }) => {
    const path = `/contracts/${contract.contract_id}`;
    const calls = await open(page, "rights", { [`PATCH ${path}`]: (_, route) => ok(route, { ...contract, current_version: 2 }) });
    await btn(page, "Download Contract").click();
    await btn(page, "Helper · Version 1").click();
    await btn(page, "Edit contract").click();
    await input(page, "Job title").fill("Senior helper");
    await btn(page, "Review").click();
    await btn(page, "Confirm").click();
    await expect.poll(() => find(calls, "PATCH", path).length).toBe(1);
    expect(find(calls, "PATCH", path)[0]?.body).toMatchObject({ base_version: 1, fields: { job_title: "Senior helper" } });
  });

  test("downloads the exact selected contract version as PDF", async ({ page }) => {
    const path = `/contracts/${contract.contract_id}/pdf`;
    const calls = await open(page, "rights", { [`GET ${path}`]: (_, route) => route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4 Fixture" }) });
    await btn(page, "Download Contract").click();
    await btn(page, "Helper · Version 1").click();
    const pending = page.waitForEvent("download");
    await btn(page, "Download Contract").last().click();
    expect((await pending).suggestedFilename()).toBe("haqmera-contract-v1.pdf");
    expect(find(calls, "GET", path)[0]?.query.get("version")).toBe("1");
  });

  test("requests a Shahmukhi explanation for the selected contract version", async ({ page }) => {
    const path = `/contracts/${contract.contract_id}/explanation`;
    const calls = await open(page, "rights", { [`GET ${path}`]: (_, route) => ok(route, { language: "pa", text: "ایہ معاہدے دی سمجھ اے۔" }) }, "pa");
    await btn(page, "معاہدہ ڈاؤن لوڈ کرو").click();
    await btn(page, "Helper · ورژن 1").click();
    await btn(page, "معاہدے دی سمجھ").click();
    await expect(exact(page, "ایہ معاہدے دی سمجھ اے۔")).toBeVisible();
    expect(find(calls, "GET", path)[0]?.query.get("language")).toBe("pa");
    expect(find(calls, "GET", path)[0]?.query.get("version")).toBe("1");
  });
});

test.describe("Profile and settings", () => {
  test("shows saved personal and employment details", async ({ page }) => {
    await open(page, "settings");
    await expect(exact(page, profile.display_name)).toBeVisible();
    await expect(exact(page, `${job.occupation} · ${job.district}`)).toBeVisible();
  });

  test("keeps settings usable when there is no saved profile or job", async ({ page }) => {
    await open(page, "settings", { "GET /profile": (_, route) => fail(route, 404, "NOT_FOUND"), "GET /employment": (_, route) => ok(route, []) });
    await expect(exact(page, "No profile saved.")).toBeVisible();
    await expect(exact(page, "No jobs saved.")).toBeVisible();
    await btn(page, "Language Preferences").click();
    await expect(btn(page, "Punjabi")).toBeVisible();
  });

  test("updates the display name only after review with the profile version", async ({ page }) => {
    let latest = profile;
    const calls = await open(page, "settings", {
      "GET /profile": (_, route) => ok(route, latest),
      "PATCH /profile": ({ body }, route) => { latest = { ...profile, ...(body as object), version: 7 }; return ok(route, latest); },
    });
    await btn(page, "Edit Profile").click();
    await input(page, "Display name").fill("Fixture Packer");
    await btn(page, "Review").click();
    noWrite(calls, "/profile");
    await btn(page, "Confirm").click();
    await expect(exact(page, "Saved.")).toBeVisible();
    expect(find(calls, "PATCH", "/profile")[0]?.headers["if-match"]).toBe('"6"');
    await expect(exact(page, "Fixture Packer")).toBeVisible();
  });

  test("preserves consent categories and saves only explicitly changed choices", async ({ page }) => {
    const calls = await open(page, "settings", { "PATCH /profile/consents": (_, route) => ok(route, { ...profile, consents: { ...profile.consents, store_wage_records: false } }) });
    await btn(page, "Privacy & Quiet Mode").click();
    const wage = switchFor(page, "Allow storage of wage records and receipts");
    await expect(wage).toBeChecked();
    await wage.click();
    noWrite(calls, "/profile/consents");
    await btn(page, "Save consent choices").click();
    await expect(exact(page, "Saved.")).toBeVisible();
    expect(find(calls, "PATCH", "/profile/consents")[0]?.body).toEqual({ consents: { store_wage_records: false } });
    await expect(switchFor(page, "Allow storage of profile details")).toBeChecked();
  });

  test("saves and re-reads quiet mode from the server", async ({ page }) => {
    let quiet = false;
    const calls = await open(page, "settings", {
      "GET /preferences": (_, route) => ok(route, preferenceView({ ...prefs, quiet_mode: quiet })),
      "PATCH /preferences": (_, route) => { quiet = true; return ok(route, preferenceView({ ...prefs, quiet_mode: quiet })); },
    });
    await btn(page, "Privacy & Quiet Mode").click();
    await switchFor(page, "Quiet mode").click();
    noWrite(calls, "/preferences");
    await btn(page, "Save quiet mode").click();
    await expect(exact(page, "Saved.")).toBeVisible();
    await btn(page, "Close").click();
    await btn(page, "Privacy & Quiet Mode").click();
    await expect(switchFor(page, "Quiet mode")).toBeChecked();
    expect(find(calls, "PATCH", "/preferences")[0]?.body).toEqual({ quiet_mode: true });
  });

  test("persists Punjabi from the language picker and localizes the controls", async ({ page }) => {
    let language = "en";
    const calls = await open(page, "settings", {
      "GET /preferences": (_, route) => ok(route, preferenceView({ ...prefs, language })),
      "PATCH /preferences": (_, route) => { language = "pa"; return ok(route, preferenceView({ ...prefs, language })); },
    });
    await btn(page, "Language Preferences").click();
    await btn(page, "Punjabi").click();
    await btn(page, "Confirm").click();
    await expect(exact(page, "محفوظ ہو گیا اے۔")).toBeVisible();
    expect(find(calls, "PATCH", "/preferences")[0]?.body).toEqual({ language: "pa", script: "native" });
  });

  test("keeps the deletion phrase LTR inside Urdu settings", async ({ page }) => {
    await open(page, "settings", {}, "ur");
    await btn(page, "میرا ڈیٹا حذف کریں").click();
    const phrase = input(page, "تصدیقی عبارت");
    await expect(phrase).toHaveCSS("direction", "ltr");
    await expect(btn(page, "اکاؤنٹ مستقل حذف کریں")).toBeDisabled();
  });

  test("keeps the male persona when saving playback options through the voice endpoint", async ({ page }) => {
    const calls = await open(page, "settings", { "PATCH /voice/preferences": (_, route) => ok(route, { ...voice, active_voice: { name: "Fixture Male Voice" }, preferences: { ...prefs, assistant_voice: "male" }, autoplay: true, speaking_rate: 1.05 }) });
    await btn(page, "Assistant Voice Settings").click();
    await expect(btn(page, "Male").or(btn(page, "Female"))).toHaveCount(0);
    await input(page, "Speaking rate").fill("1.05");
    await switchFor(page, "Autoplay").click();
    await btn(page, "Confirm").click();
    await expect(exact(page, "Fixture Male Voice")).toBeVisible();
    expect(find(calls, "PATCH", "/voice/preferences")[0]?.body).toMatchObject({ assistant_voice: "male", autoplay: true, speaking_rate: 1.05 });
  });

  test("validates listening timeout before saving voice settings", async ({ page }) => {
    const calls = await open(page, "settings");
    await btn(page, "Assistant Voice Settings").click();
    await input(page, "Listening timeout (seconds)").fill("31");
    await btn(page, "Confirm").click();
    await expect(page.getByRole("alert")).toHaveText("Check the values and try again.");
    noWrite(calls, "/voice/preferences");
  });

  test("saves matching spoken-greeting consent and preference with a frequency", async ({ page }) => {
    const calls = await open(page, "settings", { "PATCH /voice/preferences": (_, route) => ok(route, { ...voice, preferences: { ...prefs, auto_greeting: true, greeting_frequency: "every_open" }, spoken_greeting_opt_in: true }) });
    await btn(page, "Automatic Spoken Greetings").click();
    await switchFor(page, "Spoken greeting consent").click();
    await btn(page, "Every open").click();
    await btn(page, "Confirm").click();
    await expect(exact(page, "Saved.")).toBeVisible();
    expect(find(calls, "PATCH", "/voice/preferences")[0]?.body).toEqual({ auto_greeting: true, greeting_frequency: "every_open", spoken_greeting_opt_in: true });
  });

  test("persists accessibility mode and text size together without changing voice", async ({ page }) => {
    const calls = await open(page, "settings", { "PATCH /preferences": (_, route) => ok(route, preferenceView({ ...prefs, text_size: "extra_large", accessibility_mode: "screen_reader" })) });
    await btn(page, "Accessibility Settings").click();
    await btn(page, "Extra large").click();
    await btn(page, "Screen reader").click();
    await btn(page, "Confirm").click();
    await expect(exact(page, "Saved.")).toBeVisible();
    expect(find(calls, "PATCH", "/preferences")[0]?.body).toEqual({ text_size: "extra_large", accessibility_mode: "screen_reader" });
  });

  test("edits employment with its own If-Match version", async ({ page }) => {
    const path = `/employment/${job.employment_id}`;
    const calls = await open(page, "settings", { [`PATCH ${path}`]: (_, route) => ok(route, { ...job, occupation: "Fixture helper", version: 3 }) });
    await btn(page, "Edit Profile").click();
    await btn(page, "Edit job").click();
    await input(page, "Occupation").fill("Fixture helper");
    await btn(page, "Review").click();
    await btn(page, "Confirm").click();
    await expect(btn(page, "Add job")).toBeVisible();
    expect(find(calls, "PATCH", path)[0]?.headers["if-match"]).toBe('"2"');
    expect(find(calls, "PATCH", path)[0]?.body).toMatchObject({ occupation: "Fixture helper" });
  });

  test("saves a new versioned agreement with the confirmed divisor", async ({ page }) => {
    const path = `/employment/${job.employment_id}/terms`;
    const calls = await open(page, "settings", {
      [`GET ${path}`]: (_, route) => ok(route, []),
      [`POST ${path}`]: (_, route) => ok(route, { terms_id: "terms-fixture" }, undefined, 201),
    });
    await btn(page, "Edit Profile").click();
    await btn(page, "Wage agreements").click();
    await btn(page, "Add wage agreement").click();
    await btn(page, "Monthly").click();
    await input(page, "Amount (PKR)").fill("38000");
    await input(page, "Working days per month").fill("26");
    await btn(page, "Review").click();
    noWrite(calls, path);
    await btn(page, "Confirm").click();
    await expect(btn(page, "Add wage agreement")).toBeVisible();
    expect(find(calls, "POST", path)[0]?.body).toMatchObject({ arrangement: "monthly", employment_id: job.employment_id, rate_pkr: "38000", working_days_per_month: 26 });
    expect(find(calls, "POST", path)[0]?.headers["idempotency-key"]).toBeTruthy();
  });

  test("replays and advances the backend-guided tour", async ({ page }) => {
    const calls = await open(page, "settings", {
      "POST /assistant/tour/progress": ({ body }, route) => ok(route, { ...tour, state: "playing", current_index: (body as { action: string }).action === "next" ? 1 : 0 }),
    });
    await btn(page, "Replay App Tour").click();
    await btn(page, "Start tour").click();
    await expect(exact(page, "Fixture guide one.")).toBeVisible();
    await btn(page, "Next").click();
    await expect(exact(page, "Fixture guide two.")).toBeVisible();
    expect(find(calls, "POST", "/assistant/tour/progress").map(({ body }) => body)).toEqual([{ action: "replay", index: 0 }, { action: "next" }]);
  });

  test("downloads the server account export as private JSON", async ({ page }) => {
    const mockExport = { schema_version: 2, documents: { profile: { display_name: "Fixture Export" } } };
    await open(page, "settings", { "GET /account/export": (_, route) => ok(route, mockExport) });
    await btn(page, "Export My Data").click();
    const pending = page.waitForEvent("download");
    await btn(page, "Download JSON").click();
    const download = await pending;
    expect(download.suggestedFilename()).toBe("haqmera-account.json");
    expect(JSON.parse(await readFile((await download.path())!, "utf8"))).toEqual(mockExport);
  });

  test("requests the authenticated ZIP format for private files", async ({ page }) => {
    const calls = await open(page, "settings", { "GET /account/export": (_, route) => route.fulfill({ contentType: "application/zip", body: Buffer.from("PK\u0003\u0004fixture") }) });
    await btn(page, "Export My Data").click();
    const pending = page.waitForEvent("download");
    await btn(page, "Download ZIP with files").click();
    expect((await pending).suggestedFilename()).toBe("haqmera-account.zip");
    expect(find(calls, "GET", "/account/export")[0]?.query.get("format")).toBe("zip");
  });

  test("requires the exact deletion phrase and logs out after confirmed deletion", async ({ page }) => {
    const calls = await open(page, "settings", { "DELETE /account": (_, route) => ok(route, { auth_account_deleted: true, deleted_collections: ["profile"] }) });
    await btn(page, "Delete My Data").click();
    await input(page, "Confirmation phrase").fill("DELETE MY ACCOUNT ");
    await expect(btn(page, "Delete account permanently")).toBeDisabled();
    noWrite(calls, "/account");
    await input(page, "Confirmation phrase").fill("DELETE MY ACCOUNT");
    const notice = page.waitForEvent("dialog").then(async (dialog) => { const message = dialog.message(); await dialog.accept(); return message; });
    await btn(page, "Delete account permanently").click();
    expect(await notice).toBe("Account and data deleted.");
    await expect.poll(() => page.evaluate(() => localStorage.getItem("haqmera.auth.v1"))).toBeNull();
    expect(find(calls, "DELETE", "/account")[0]?.body).toEqual({ confirmation: "DELETE MY ACCOUNT" });
  });

  test("keeps incomplete deletion distinct from successful account removal", async ({ page }) => {
    await open(page, "settings", { "DELETE /account": (_, route) => fail(route, 503) });
    await btn(page, "Delete My Data").click();
    await input(page, "Confirmation phrase").fill("DELETE MY ACCOUNT");
    await btn(page, "Delete account permanently").click();
    await expect(page.getByRole("alert")).toHaveText("Deletion could not be verified. Some saved data may already be gone.");
    expect(await page.evaluate(() => localStorage.getItem("haqmera.auth.v1") !== null)).toBe(true);
  });

  test("clears the auth session and protected screen on local logout", async ({ page }) => {
    const calls = await open(page, "settings");
    await btn(page, "Log Out").click();
    await btn(page, "Log Out").last().click();
    await expect(exact(page, profile.display_name)).toHaveCount(0);
    expect(await page.evaluate(() => localStorage.getItem("haqmera.auth.v1"))).toBeNull();
    noWrite(calls, "/account/logout-all");
  });
});

if (process.env.HAQMERA_MONEY_LIVE === "1") {
  test("replays a diary write and reads the deployed ledger through the proxy @live", async ({ request }) => {
    test.setTimeout(120_000);
    const env = await readFile(".env.local", "utf8");
    const firebaseKey = env.match(/^EXPO_PUBLIC_FIREBASE_API_KEY=(.+)$/m)?.[1]?.trim().replace(/^["']|["']$/g, "");
    if (!firebaseKey) throw new Error("Public Firebase key missing from .env.local");
    const firebase = (action: string) => `https://identitytoolkit.googleapis.com/v1/accounts:${action}?key=${encodeURIComponent(firebaseKey)}`;
    const signUp = await request.post(firebase("signUp"), {
      data: { email: `smoke-${randomUUID()}@example.com`, password: randomUUID(), returnSecureToken: true },
      timeout: 15_000,
    });
    expect(signUp.status(), "Firebase smoke account creation").toBe(200);
    const { idToken } = await signUp.json() as { idToken: string };
    const headers = { Authorization: `Bearer ${idToken}` };
    const deadline = { timeout: 15_000 };
    try {
      const consent = await request.patch("/api/v1/profile/consents", {
        ...deadline, headers, data: { consents: { store_wage_records: true } },
      });
      expect(consent.status(), "Wage consent").toBe(200);
      const body = { kind: "payment", amount_pkr: "17.45", payment_date: today };
      const create = { ...deadline, headers: { ...headers, "Idempotency-Key": randomUUID() }, data: body };
      const first = await request.post("/api/v1/diary/records", create);
      expect(first.status(), "Diary create").toBe(201);
      const replay = await request.post("/api/v1/diary/records", create);
      expect(replay.status(), "Diary replay").toBe(200);
      expect((await replay.json()).data.record_id).toBe((await first.json()).data.record_id);
      const totals = await request.get("/api/v1/wages/analysis", { ...deadline, headers, params: { start: today, end: today } });
      expect(totals.status(), "Ledger analysis").toBe(200);
      expect((await totals.json()).data.totals.received_pkr).toBe("17.45");
    } finally {
      const cleanup = { ...deadline, headers, data: { confirmation: "DELETE MY ACCOUNT" } };
      let complete = false;
      for (let attempt = 0; attempt < 3 && !complete; attempt++) {
        try {
          const result = await request.delete("/api/v1/account", cleanup);
          complete = result.ok() && (await result.json()).data.auth_account_deleted === true;
        } catch {
          // Retry the application's checkpointed deletion without including account data in output.
        }
      }
      expect(complete, "Smoke account and Firebase identity removed through the account endpoint").toBe(true);
    }
  });
}
