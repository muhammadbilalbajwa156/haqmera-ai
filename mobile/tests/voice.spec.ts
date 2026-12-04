import { expect, test, type APIRequestContext, type Page, type Route, type WebSocketRoute } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const agentSession = "a".repeat(32);
const voiceSession = "b".repeat(32);
const responseId = "c".repeat(32);
const confirmationId = "d".repeat(32);
const smoke = process.env.HAQMERA_VOICE_SMOKE === "1";
const expiry = () => new Date(Date.now() + 15 * 60_000).toISOString();
const pending = (session = voiceSession, expires_at = expiry()) => ({
  confirmation_id: confirmationId, session_id: session, expires_at, resolved: false,
  change: { kind: "diary_record_create", summary_for_user: "Review the proposed fictional wage.",
    payload: { records: [{ amount_pkr: "825.50", work_date: "2026-12-01", payment_date: "2026-12-02" }] } },
});
const readback = [{ amount_pkr: "825.50", work_date: "2026-12-01", payment_date: "2026-12-02" }];
const preferences = (quiet = false, autoplay = false) => ({
  autoplay, preferences: { language: "en", quiet_mode: quiet, listening_timeout_seconds: 12 },
});
const sessionData = () => ({ session_id: voiceSession, expires_at: expiry(), limits: { audio_seconds: 15, audio_bytes: 1024 * 1024 } });
const agentReply = { status: "success", message: "This is a response from the test backend.", language: "en", results: [] };
const voiceReply = {
  response_id: responseId, status: "success", text: "Turn accepted by the test backend.",
  speakable: { first: "First reply.", more: ["Second reply."] },
  transcription: { status: "ok", text: "Fictional voice transcript" },
  interrupted: false, retryable: false,
};
const micName = "Start microphone";
const stopName = "Stop microphone";

type Packet = { method: string; path: string; raw: Buffer; key?: string; auth?: string;
  json: () => Record<string, unknown> };
type Mock = (route: Route, packet: Packet) => unknown;
const ok = (route: Route, data: unknown, status = 200) =>
  route.fulfill({ status, json: { ok: true, data, error: null, schema_version: "1.0", request_id: "test" } });
const fail = (route: Route, status: number, code: string, retryable = false) =>
  route.fulfill({ status, json: { ok: false, data: null, error: {
    code, message: "Synthetic error from test backend.", retryable,
  }, schema_version: "1.0", request_id: "test" } });

function silence() {
  const bytes = Buffer.alloc(44 + 16000);
  bytes.write("RIFF", 0);
  bytes.writeUInt32LE(bytes.length - 8, 4);
  bytes.write("WAVEfmt ", 8);
  bytes.writeUInt32LE(16, 16);
  bytes.writeUInt16LE(1, 20);
  bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(16000, 24);
  bytes.writeUInt32LE(32000, 28);
  bytes.writeUInt16LE(2, 32);
  bytes.writeUInt16LE(16, 34);
  bytes.write("data", 36);
  bytes.writeUInt32LE(bytes.length - 44, 40);
  return bytes.toString("base64");
}
const audio = { status: "ok", audio: { mime_type: "audio/wav", audio_base64: silence() } };

async function mockApi(page: Page, overrides: Record<string, Mock> = {}) {
  const calls: Packet[] = [];
  const defaults: Record<string, Mock> = {
    "GET /preferences": (route) => ok(route, { preferences: {
      ...preferences().preferences, language: new URL(page.url()).searchParams.get("lang") ?? "en", script: "native",
    } }),
    // The merged shell checks onboarding before it mounts any protected voice entry point.
    "GET /onboarding/status": (route) => {
      const language = new URL(page.url()).searchParams.get("lang") ?? "en";
      return route.fulfill({ headers: { ETag: '"1"' }, json: {
        ok: true, data: { status: "completed", step: "review", localisation: {
          language, script: "native", direction: language === "en" ? "ltr" : "rtl",
        } }, error: null, schema_version: "1.0", request_id: "test",
      } });
    },
    "GET /voice/preferences": (route) => ok(route, preferences()),
    "PATCH /voice/preferences": (route, request) => ok(route,
      preferences(request.json().quiet_mode === true, request.json().autoplay === true)),
    "POST /sessions": (route) => ok(route, { session_id: agentSession }, 201),
    "POST /assistant/message": (route) => ok(route, agentReply),
    "POST /agent/confirm": (route) => ok(route, { ...agentReply, message: "Decision accepted by the test backend." }),
    "POST /voice/session": (route) => ok(route, sessionData()),
    "POST /voice/message": (route) => ok(route, voiceReply),
    "POST /voice/synthesize": (route) => ok(route, audio),
    "POST /voice/confirm-action": (route) => ok(route, {
      status: "resolved", text: "Voice decision accepted by the test backend.", speakable: { first: "", more: [] },
    }),
    "POST /voice/interrupt": (route) => ok(route, { session_id: voiceSession, interrupted: true }),
    "POST /voice/end": (route) => ok(route, { session_id: voiceSession, ended: true }),
    "POST /evidence": (route) => ok(route, { evidence_id: "fictional-document", content_type: "text/plain",
      scan_status: "not_scanned" }, 201),
  };
  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname.slice("/api/v1".length);
    const raw = req.postDataBuffer() ?? Buffer.alloc(0);
    const packet: Packet = {
      method: req.method(), path, raw, key: req.headers()["idempotency-key"], auth: req.headers().authorization,
      json: () => JSON.parse(raw.toString("utf8") || "{}"),
    };
    calls.push(packet);
    const key = `${packet.method} ${path}`;
    const handler = overrides[key] ?? defaults[key];
    if (handler) await handler(route, packet);
    else await fail(route, 404, "NOT_FOUND");
  });
  return calls;
}

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const input = (page: Page) => page.getByRole("textbox", { name: "Type a message" });
const call = (calls: Packet[], path: string, method = "POST") => calls.filter((item) => item.path === path && item.method === method);
const utterance = (packet: Packet) => /name="utterance_id"\r\n\r\n([^\r]+)/.exec(packet.raw.toString("latin1"))?.[1];

type BrowserFixture = typeof window & { voiceTestTracks: MediaStreamTrack[]; voiceTestMicCalls: number };
async function installSession(page: Page, mic: "allow" | "deny" | "unavailable" = "allow", signedIn = true) {
  await page.addInitScript(({ mic, signedIn }) => {
    if (signedIn) localStorage.setItem("haqmera.auth.v1", JSON.stringify({
      uid: "fictional-voice-worker", email: "worker@example.test", idToken: "fixture-token",
      refreshToken: "fixture-refresh", expiresAt: Date.now() + 3_600_000,
    }));
    const host = window as BrowserFixture;
    host.voiceTestTracks = [];
    host.voiceTestMicCalls = 0;
    if (mic === "unavailable") Object.defineProperty(navigator.mediaDevices, "getUserMedia", { value: undefined });
    else Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      async value() {
        host.voiceTestMicCalls++;
        if (mic === "deny") throw new DOMException("Fixture denial", "NotAllowedError");
        const context = new AudioContext();
        await context.resume();
        const destination = context.createMediaStreamDestination();
        const tone = context.createOscillator();
        tone.connect(destination);
        tone.start();
        host.voiceTestTracks.push(...destination.stream.getTracks());
        for (const track of destination.stream.getTracks()) {
          const original = track.stop.bind(track);
          track.stop = () => { original(); void context.close().catch(() => undefined); };
        }
        return destination.stream;
      },
    });
  }, { mic, signedIn });
}

async function enter(page: Page, screen = "assistant", lang = "en") {
  await page.goto(`/?screen=${screen}&lang=${lang}`);
}
async function ready(page: Page, overrides?: Record<string, Mock>, mic?: "allow" | "deny" | "unavailable") {
  await installSession(page, mic);
  const calls = await mockApi(page, overrides);
  await enter(page);
  await expect(button(page, micName)).toBeVisible();
  return calls;
}
async function type(page: Page, text: string) {
  if (!(await input(page).isVisible())) await button(page, "Text").click();
  await input(page).fill(text);
  await button(page, "Send message").click();
}
async function turnMode(page: Page) {
  await page.evaluate(() => { (globalThis as { __haqmeraVoiceTurn?: boolean }).__haqmeraVoiceTurn = true; });
}

async function record(page: Page) {
  await button(page, micName).click();
  await expect(page.getByText("Recording…", { exact: true })).toBeVisible();
  // Give the real worklet at least two 40 ms frames to transfer.
  await page.waitForFunction(() => (window as BrowserFixture).voiceTestTracks.length > 0);
  await page.waitForTimeout(180);
  await button(page, stopName).click();
}

function sendEvent(socket: WebSocketRoute, event: Record<string, unknown>) {
  socket.send(JSON.stringify(event));
}
async function mockLive(page: Page, options: { ready?: boolean; resumeId?: string } = {}) {
  const opens: Record<string, unknown>[] = [];
  const controls: Record<string, unknown>[] = [];
  const frames: Buffer[] = [];
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket("**/api/v1/voice/live", (socket) => {
    sockets.push(socket);
    socket.onMessage((packet) => {
      if (typeof packet !== "string") {
        frames.push(packet);
        return;
      }
      const event = JSON.parse(packet);
      if (event.type === "start") {
        opens.push(event);
        if (options.ready !== false) sendEvent(socket, { type: "ready", quiet: false, resume_id: options.resumeId });
      } else controls.push(event);
    });
  });
  return { opens, controls, frames, sockets, get socket() { return sockets.at(-1)!; } };
}
async function startLive(page: Page) {
  await button(page, micName).click();
  await expect(page.getByText("Live · microphone on", { exact: true })).toBeVisible();
}

test.describe("Voice assistant with mocked API", () => {
  test.skip(smoke, "Select this group without HAQMERA_VOICE_SMOKE.");
  test("shows the empty state without a sample exchange or opening the microphone", async ({ page }) => {
    const calls = await ready(page);
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
    await expect(page.getByText("Start the microphone or type a message to ask for help.")).toBeVisible();
    await expect(page.getByText(/Hello! How can I help you|Rashid Ali/)).toHaveCount(0);
    expect(call(calls, "/voice/preferences", "GET")).toHaveLength(1);
    expect(call(calls, "/sessions")).toHaveLength(0);
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestMicCalls)).toBe(0);
  });

  test("renders a preferences loading state until the server returns", async ({ page }) => {
    let release!: () => void;
    const pending = new Promise<void>((resolve) => { release = resolve; });
    await ready(page, { "GET /voice/preferences": async (route) => { await pending; await ok(route, preferences()); } });
    await expect(page.getByText("Loading voice settings…")).toBeVisible();
    release();
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
  });

  test("retries an unavailable preferences request", async ({ page }) => {
    let count = 0;
    await ready(page, { "GET /voice/preferences": (route) => ++count === 1
      ? fail(route, 503, "STORAGE_UNAVAILABLE", true) : ok(route, preferences()) });
    await expect(page.getByText("Voice settings are unavailable. Retry to enable audio playback.")).toBeVisible();
    await button(page, "Retry").click();
    await expect(page.getByText("Voice settings are unavailable. Retry to enable audio playback.")).toHaveCount(0);
    expect(count).toBe(2);
  });

  test("persists quiet mode with the preferences PATCH", async ({ page }) => {
    const calls = await ready(page);
    await button(page, "Voice settings").click();
    await button(page, "Quiet mode").click();
    await expect(button(page, "Quiet mode")).toHaveAttribute("aria-pressed", "true");
    expect(call(calls, "/voice/preferences", "PATCH")[0]?.json()).toEqual({ quiet_mode: true });
  });

  test("uses saved autoplay and updates it from settings", async ({ page }) => {
    const calls = await ready(page, { "GET /voice/preferences": (route) => ok(route, preferences(false, true)) });
    await button(page, "Voice settings").click();
    await expect(button(page, "Play voice replies automatically")).toHaveAttribute("aria-pressed", "true");
    await button(page, "Play voice replies automatically").click();
    await expect(button(page, "Play voice replies automatically")).toHaveAttribute("aria-pressed", "false");
    expect(call(calls, "/voice/preferences", "PATCH")[0]?.json()).toEqual({ autoplay: false });
  });

  test("keeps the saved quiet setting when its update fails and retries the same patch", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "PATCH /voice/preferences": (route) => ++count === 1
      ? fail(route, 503, "STORAGE_UNAVAILABLE", true) : ok(route, preferences(true)) });
    await button(page, "Voice settings").click();
    await button(page, "Quiet mode").click();
    await expect(button(page, "Quiet mode")).toHaveAttribute("aria-pressed", "false");
    await button(page, "Retry").last().click();
    await expect(button(page, "Quiet mode")).toHaveAttribute("aria-pressed", "true");
    expect(call(calls, "/voice/preferences", "PATCH").map((item) => item.json())).toEqual([
      { quiet_mode: true }, { quiet_mode: true },
    ]);
  });

  test("renders Urdu controls and the input in right-to-left direction", async ({ page }) => {
    await installSession(page);
    await mockApi(page);
    await enter(page, "assistant", "ur");
    await button(page, "تحریر").click();
    const field = page.getByRole("textbox", { name: "پیغام لکھیں" });
    await expect(field).toHaveCSS("direction", "rtl");
    await expect(button(page, "مائیک شروع کریں")).toBeVisible();
  });

  test("renders Shahmukhi controls and asks before enabling experimental playback", async ({ page }) => {
    await installSession(page);
    await mockApi(page);
    await enter(page, "assistant", "pa");
    await expect(page.getByText("پنجابی گل بات آزمائشی اے۔ لکھ کے وی گل کر سکدے او۔")).toBeVisible();
    await button(page, "آواز دیاں ترتیباں").click();
    await expect(button(page, "پنجابی دی آزمائشی آواز چالو کرو")).toHaveAttribute("aria-pressed", "false");
    await button(page, "بند کرو").click();
    await button(page, "لکھو").click();
    await expect(page.getByRole("textbox", { name: "سنیہا لکھو" })).toHaveCSS("direction", "rtl");
  });

  test("shows English text in left-to-right direction and rejects blank messages", async ({ page }) => {
    const calls = await ready(page);
    await button(page, "Text").click();
    await input(page).fill("   ");
    await expect(input(page)).toHaveCSS("direction", "ltr");
    await expect(button(page, "Send message")).toBeDisabled();
    expect(call(calls, "/assistant/message")).toHaveLength(0);
  });

  test("sends an authenticated text turn and clears the sent draft after the response", async ({ page }) => {
    const calls = await ready(page);
    await type(page, "  Explain a fictional work term.  ");
    await expect(page.getByText(agentReply.message)).toBeVisible();
    await expect(input(page)).toHaveValue("");
    const session = call(calls, "/sessions")[0];
    const turn = call(calls, "/assistant/message")[0];
    expect(session?.key).toBeTruthy();
    expect(turn?.auth).toBe("Bearer fixture-token");
    expect(turn?.json()).toEqual({ session_id: agentSession, text: "Explain a fictional work term.",
      client_language: "en", source: "text", client_script: "native", client_operation_id: turn?.key });
  });

  test("reuses a conversation for subsequent text turns but generates a new operation ID", async ({ page }) => {
    const calls = await ready(page);
    await type(page, "First fictional question");
    await expect(input(page)).toHaveValue("");
    await type(page, "Second fictional question");
    await expect(input(page)).toHaveValue("");
    expect(call(calls, "/sessions")).toHaveLength(1);
    expect(new Set(call(calls, "/assistant/message").map((item) => item.key)).size).toBe(2);
  });

  test("retains the draft and operation ID on a retryable text failure", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /assistant/message": (route) => ++count === 1
      ? fail(route, 503, "MODEL_UNAVAILABLE", true) : ok(route, agentReply) });
    await type(page, "Fictional retry text");
    await expect(button(page, "Send message")).toBeEnabled();
    await expect(input(page)).toHaveValue("Fictional retry text");
    await button(page, "Send message").click();
    await expect(input(page)).toHaveValue("");
    expect(call(calls, "/assistant/message").map((item) => item.key)).toEqual([expect.any(String), expect.any(String)]);
    expect(call(calls, "/assistant/message")[0]?.json()).toEqual(call(calls, "/assistant/message")[1]?.json());
    await expect(page.getByText("Fictional retry text", { exact: true })).toHaveCount(1);
  });

  test("creates a new text conversation after its old session returns 404", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /assistant/message": (route) => ++count === 1
      ? fail(route, 404, "NOT_FOUND") : ok(route, agentReply) });
    await type(page, "Reopen this fictional conversation.");
    await expect(button(page, "Send message")).toBeEnabled();
    await button(page, "Send message").click();
    await expect(input(page)).toHaveValue("");
    expect(call(calls, "/sessions")).toHaveLength(2);
    expect(call(calls, "/sessions")[0]?.key).not.toBe(call(calls, "/sessions")[1]?.key);
  });

  test("treats a failed workflow inside HTTP 200 as a failure", async ({ page }) => {
    await ready(page, { "POST /assistant/message": (route) => ok(route, {
      ...agentReply, status: "permission_denied", message: "The worker needs consent.",
      results: [{ data: {}, error_code: "CONSENT_REQUIRED" }],
    }) });
    await type(page, "Fictional request needing consent");
    await expect(page.getByText("The worker needs consent.")).toBeVisible();
    await expect(page.getByText("This request needs consent in Privacy settings.")).toBeVisible();
    await expect(input(page)).toHaveValue("Fictional request needing consent");
    await expect(button(page, "Approve change")).toHaveCount(0);
  });

  test("displays structured verified citations and filters unverified sources", async ({ page }) => {
    await ready(page, { "POST /assistant/message": (route) => ok(route, { ...agentReply,
      results: [{ data: { answer: { claims: [{ text: "Fictional verified guidance.", citations: [
        { title: "Test official provision", official_url: "https://example.test/legal", section_ref: "1", verification_status: "verified" },
        { title: "Unverified fixture", official_url: "https://example.test/unverified", verification_status: "unverified" },
      ] }] } } }],
    }) });
    await type(page, "Show sources for this fictional question.");
    await expect(page.getByRole("link", { name: "Test official provision · 1" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Unverified fixture" })).toHaveCount(0);
  });

  test("renders returned Urdu and Roman Urdu content in their own directions", async ({ page }) => {
    let count = 0;
    await ready(page, { "POST /assistant/message": (route) => ok(route, ++count === 1
      ? { ...agentReply, language: "ur", script: "native", message: "کام کے بارے میں فرضی جواب۔" }
      : { ...agentReply, language: "ur", script: "roman", message: "Kaam ke baare mein farzi jawaab." }) });
    await type(page, "First fictional language question.");
    await expect(page.getByText("کام کے بارے میں فرضی جواب۔")).toHaveCSS("direction", "rtl");
    await type(page, "Second fictional language question.");
    await expect(page.getByText("Kaam ke baare mein farzi jawaab.")).toHaveCSS("direction", "ltr");
  });

  test("shows exact financial terms before explicit text approval", async ({ page }) => {
    const calls = await ready(page, { "POST /assistant/message": (route) => ok(route, {
      ...agentReply, status: "needs_confirmation", pending_confirmation: pending(agentSession),
    }) });
    await type(page, "Create a fictional wage proposal.");
    await expect(page.getByText("825.50", { exact: true })).toBeVisible();
    await expect(page.getByText("2026-12-01", { exact: true })).toBeVisible();
    await expect(page.getByText("2026-12-02", { exact: true })).toBeVisible();
    expect(call(calls, "/agent/confirm")).toHaveLength(0);
    await button(page, "Approve change").click();
    await expect(page.getByText("Decision accepted by the test backend.")).toBeVisible();
    expect(call(calls, "/agent/confirm")[0]?.json()).toEqual({
      session_id: agentSession, confirmation_id: confirmationId, approved: true,
    });
    expect(call(calls, "/voice/confirm-action")).toHaveLength(0);
  });

  test("declines a text proposal explicitly through the agent endpoint", async ({ page }) => {
    const calls = await ready(page, { "POST /assistant/message": (route) => ok(route, {
      ...agentReply, status: "needs_confirmation", pending_confirmation: pending(agentSession),
    }) });
    await type(page, "Draft a fictional change.");
    await button(page, "Decline change").click();
    await expect(button(page, "Approve change")).toHaveCount(0);
    expect(call(calls, "/agent/confirm")[0]?.json().approved).toBe(false);
  });

  test("prevents approving a foreign-session proposal", async ({ page }) => {
    const calls = await ready(page, { "POST /assistant/message": (route) => ok(route, {
      ...agentReply, status: "needs_confirmation", pending_confirmation: pending(voiceSession),
    }) });
    await type(page, "Ask for a fictional proposal.");
    await expect(page.getByText(agentReply.message)).toBeVisible();
    await expect(button(page, "Approve change")).toHaveCount(0);
    expect(call(calls, "/agent/confirm")).toHaveLength(0);
  });

  test("makes no protected API calls before the auth session is available", async ({ page }) => {
    await installSession(page, "allow", false);
    const calls = await mockApi(page);
    await enter(page);
    await expect(button(page, micName)).toHaveCount(0);
    expect(call(calls, "/voice/preferences", "GET")).toHaveLength(0);
    expect(call(calls, "/sessions")).toHaveLength(0);
  });

  test("reports microphone permission denial and leaves text available", async ({ page }) => {
    const calls = await ready(page, {}, "deny");
    await button(page, micName).click();
    await expect(page.getByText("Microphone permission is required. Check your device settings or use Text.")).toBeVisible();
    expect(call(calls, "/sessions")).toHaveLength(0);
    await type(page, "Continue in text.");
    await expect(page.getByText(agentReply.message)).toBeVisible();
  });

  test("reports unsupported capture without creating a paid Live session", async ({ page }) => {
    const calls = await ready(page, {}, "unavailable");
    await button(page, micName).click();
    await expect(page.getByText("Microphone capture is unavailable here. Use Text.")).toBeVisible();
    expect(call(calls, "/sessions")).toHaveLength(0);
  });

  test("sends the authenticated Live start frame without a token in the URL", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    expect(transport.opens).toEqual([{ type: "start", token: "fixture-token", session_id: agentSession, language: "en", resume: false }]);
    expect(transport.socket.url()).toMatch(/\/api\/v1\/voice\/live$/);
    expect(call(calls, "/sessions")).toHaveLength(1);
  });

  test("sends 40 ms PCM16 frames only after ready", async ({ page }) => {
    const transport = await mockLive(page, { ready: false });
    await ready(page);
    await button(page, micName).click();
    await expect.poll(() => transport.opens.length).toBe(1);
    await expect(page.getByText("Connecting to live voice…")).toBeVisible();
    expect(transport.frames).toHaveLength(0);
    sendEvent(transport.socket, { type: "ready", quiet: false });
    await expect.poll(() => transport.frames.length).toBeGreaterThan(1);
    expect(transport.frames[0]?.byteLength).toBe(1280);
    expect(transport.frames[0]?.some((byte) => byte !== 0)).toBe(true);
  });

  test("stops the local microphone and signals audio_end on Live", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    await button(page, stopName).click();
    await expect.poll(() => transport.controls.map((event) => event.type)).toContain("audio_end");
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestTracks.every((track) => track.readyState === "ended"))).toBe(true);
  });

  test("restarts capture on the existing Live socket", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    await button(page, stopName).click();
    await startLive(page);
    expect(transport.opens).toHaveLength(1);
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestMicCalls)).toBe(2);
  });

  test("replaces an interim transcript with the final input caption", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "transcript_interim", text: "Fictional partial caption" });
    await expect(page.getByText("Fictional partial caption")).toBeVisible();
    sendEvent(transport.socket, { type: "transcript", source: "input", text: "Fictional corrected caption", final: true });
    await expect(page.getByText("Fictional corrected caption")).toBeVisible();
    await expect(page.getByText("Fictional partial caption")).toHaveCount(0);
  });

  test("joins Live output fragments and preserves the final transcript", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "transcript", source: "output", text: "First fragment ", final: false });
    sendEvent(transport.socket, { type: "transcript", source: "output", text: "continues.", final: true });
    sendEvent(transport.socket, { type: "turn_complete" });
    await expect(page.getByText("First fragment continues.")).toHaveCount(1);
  });

  test("offers text when the Live caption is unavailable", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "caption_unavailable" });
    await expect(page.getByText("Caption unavailable. Try speaking again or use Text.")).toBeVisible();
    await button(page, "Text").click();
    await expect(input(page)).toBeVisible();
    await expect.poll(() => transport.controls.map((event) => event.type)).toContain("end");
  });

  test("shows Live guidance as guidance without adding approval buttons", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "guidance", text: "Choose a fictional employer first." });
    await expect(page.getByText("Choose a fictional employer first.")).toBeVisible();
    await expect(button(page, "Approve change")).toHaveCount(0);
  });

  test("discards unverified output when the safety gate sends a correction", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "transcript", source: "output", final: false, text: "Unverified fictional output." });
    await expect(page.getByText("Unverified fictional output.")).toBeVisible();
    sendEvent(transport.socket, { type: "interrupted", reason: "unverified" });
    sendEvent(transport.socket, { type: "safety_fallback", text: "Check the proposed change in the app.", language: "en" });
    await expect(page.getByText("Unverified fictional output.")).toHaveCount(0);
    await expect(page.getByText("Check the proposed change in the app.")).toBeVisible();
    await expect.poll(() => call(calls, "/voice/synthesize")[0]?.json().text).toBe("Check the proposed change in the app.");
  });

  test("renders Live verified statements and ignores an unsafe link scheme", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "rights", disclaimer: "Fictional disclaimer.", verified_statements: [
      { text: "Fictional legal statement.", sources: [
        { url: "https://example.test/law", title: "Fictional official source", section: "2" },
        { url: "javascript:void(0)", title: "Blocked URI fixture" },
      ] },
    ] });
    await expect(page.getByText("Fictional disclaimer.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Fictional official source · 2" })).toBeVisible();
    await expect(page.getByText("Blocked URI fixture")).toHaveCount(0);
  });

  test("shows and confirms a Live wage proposal through the agent endpoint", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "confirmation", ...pending(agentSession), summary: "Check the Live payment.",
      financial_readback: readback });
    await expect(page.getByText("825.50", { exact: true })).toBeVisible();
    expect(call(calls, "/agent/confirm")).toHaveLength(0);
    await button(page, "Approve change").click();
    await expect(page.getByText("Decision accepted by the test backend.")).toBeVisible();
    expect(call(calls, "/agent/confirm")[0]?.json()).toEqual({
      session_id: agentSession, confirmation_id: confirmationId, approved: true,
    });
  });

  test("ignores a duplicate Live confirmation after resolution", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    const event = { type: "confirmation", ...pending(agentSession), summary: "Check the fictional payment." };
    sendEvent(transport.socket, event);
    sendEvent(transport.socket, event);
    await expect(button(page, "Decline change")).toHaveCount(1);
    await button(page, "Decline change").click();
    await expect(button(page, "Decline change")).toHaveCount(0);
    sendEvent(transport.socket, event);
    sendEvent(transport.socket, { type: "guidance", text: "Another fixture event." });
    await expect(page.getByText("Another fixture event.")).toBeVisible();
    await expect(button(page, "Approve change")).toHaveCount(0);
    expect(call(calls, "/agent/confirm")).toHaveLength(1);
  });

  test("rejects expired Live approvals locally", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "confirmation", ...pending(agentSession, "2020-01-01T00:00:00Z"),
      summary: "Expired fictional proposal." });
    await button(page, "Approve change").click();
    await expect(page.getByText("This proposal expired. Ask HaqMera again.")).toBeVisible();
    expect(call(calls, "/agent/confirm")).toHaveLength(0);
  });

  test("locks approval intent after a lost response and reuses its key", async ({ page }) => {
    let count = 0;
    const transport = await mockLive(page);
    const calls = await ready(page, { "POST /agent/confirm": (route) => ++count === 1
      ? route.abort("failed") : ok(route, agentReply) });
    await startLive(page);
    sendEvent(transport.socket, { type: "confirmation", ...pending(agentSession), summary: "Retry the exact decision." });
    await button(page, "Approve change").click();
    await expect(page.getByText("Connection unavailable. Check your connection and retry.")).toBeVisible();
    await expect(button(page, "Decline change")).toBeDisabled();
    await button(page, "Approve change").click();
    await expect(button(page, "Approve change")).toHaveCount(0);
    const confirms = call(calls, "/agent/confirm");
    expect(confirms[0]?.key).toBeTruthy();
    expect(confirms[0]?.key).toBe(confirms[1]?.key);
    expect(confirms[0]?.json()).toEqual(confirms[1]?.json());
  });

  test("pauses frames on server reconnecting and resumes on ready", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "reconnecting" });
    await expect(page.getByText("Reconnecting to live voice…")).toBeVisible();
    const frameCount = transport.frames.length;
    await page.waitForTimeout(150);
    expect(transport.frames.length).toBe(frameCount);
    sendEvent(transport.socket, { type: "ready", quiet: false });
    await expect.poll(() => transport.frames.length).toBeGreaterThan(frameCount);
  });

  test("falls back to a new recording on an unrecoverable Live error", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    sendEvent(transport.socket, { type: "error", code: "MODEL_UNAVAILABLE", fallback: true });
    await expect(page.getByText(/The line dropped/)).toBeVisible();
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestTracks[0]?.readyState)).toBe("ended");
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    expect(call(calls, "/voice/message")).toHaveLength(1);
  });

  test("identifies Live authentication expiry without opening a fallback session", async ({ page }) => {
    const transport = await mockLive(page);
    const calls = await ready(page);
    await startLive(page);
    transport.socket.close({ code: 4401 });
    await expect(page.getByText("Sign in to use HaqMera Assistant.")).toBeVisible();
    expect(call(calls, "/voice/session")).toHaveLength(0);
  });

  test("reports the Live budget or duration limit", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    transport.socket.close({ code: 4408 });
    await expect(page.getByText("Voice limit reached. Try again later or use Text.")).toBeVisible();
  });

  test("mutes playback while retaining Live input", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    await button(page, "Mute sound").click();
    const before = transport.frames.length;
    transport.socket.send(Buffer.alloc(24000));
    sendEvent(transport.socket, { type: "turn_complete" });
    await expect(button(page, "Repeat")).toBeDisabled();
    await expect.poll(() => transport.frames.length).toBeGreaterThan(before);
    await button(page, "Unmute sound").click();
    await expect(button(page, "Repeat")).toBeEnabled();
  });

  test("schedules and replays Live PCM and drops it on interrupt", async ({ page }) => {
    type Chunk = { start: number; now: number; duration: number; sampleRate: number };
    type AudioFixture = Window & { pcmChunks: Chunk[]; pcmStops: number };
    await page.addInitScript(() => {
      const host = window as unknown as AudioFixture;
      host.pcmChunks = [];
      host.pcmStops = 0;
      const { start, stop } = AudioBufferSourceNode.prototype;
      AudioBufferSourceNode.prototype.start = function (...args: Parameters<typeof start>) {
        const [when = 0] = args;
        if (this.buffer) host.pcmChunks.push({ start: when, now: this.context.currentTime,
          duration: this.buffer.duration, sampleRate: this.buffer.sampleRate });
        start.apply(this, args);
      };
      AudioBufferSourceNode.prototype.stop = function (when?: number) {
        host.pcmStops++;
        stop.call(this, when);
      };
    });
    const playback = () => page.evaluate(() => {
      const { pcmChunks, pcmStops } = window as unknown as AudioFixture;
      return { pcmChunks, pcmStops };
    });
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    transport.socket.send(Buffer.alloc(48000));
    transport.socket.send(Buffer.alloc(48000));
    await expect(page.getByText("Playing reply…")).toBeVisible();
    sendEvent(transport.socket, { type: "transcript", source: "output", text: "Fictional spoken reply.", final: true });
    sendEvent(transport.socket, { type: "turn_complete", awaiting_response: true });
    sendEvent(transport.socket, { type: "turn_complete" });
    await expect(button(page, "Repeat")).toBeEnabled();
    await expect(page.getByText("Playing reply…")).toBeVisible();
    const { pcmChunks, pcmStops } = await playback();
    expect(pcmStops).toBe(0);
    expect(pcmChunks.map((chunk) => chunk.sampleRate)).toEqual([24000, 24000]);
    const first = pcmChunks[0]!;
    const second = pcmChunks[1]!;
    expect(first.start - first.now).toBeGreaterThanOrEqual(0.15);
    expect(first.start - first.now).toBeLessThanOrEqual(0.25);
    expect(second.start).toBeCloseTo(first.start + first.duration, 6);
    await button(page, "Repeat").click();
    await expect.poll(async () => (await playback()).pcmChunks.length).toBe(3);
    const beforeInterrupt = (await playback()).pcmStops;
    await button(page, "Interrupt").click();
    await expect.poll(() => transport.controls.map((event) => event.type)).toContain("interrupt");
    expect((await playback()).pcmStops).toBeGreaterThan(beforeInterrupt);
    await expect(button(page, "Repeat")).toBeDisabled();
  });

  test("drains scheduled Live PCM when the server ends normally", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    transport.socket.send(Buffer.alloc(48000));
    sendEvent(transport.socket, { type: "turn_complete" });
    sendEvent(transport.socket, { type: "ended" });
    await expect(button(page, micName)).toBeVisible();
    await expect(page.getByText("Playing reply…")).toBeVisible();
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
  });

  test("sends end and releases Live microphone on ending a call", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    await button(page, "End call").click();
    await expect.poll(() => transport.controls.map((event) => event.type)).toContain("end");
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestTracks[0]?.readyState)).toBe("ended");
  });

  test("closes the socket and stops capture when leaving screen 04", async ({ page }) => {
    const transport = await mockLive(page);
    await ready(page);
    await startLive(page);
    await button(page, "Go back").click();
    await expect(button(page, micName)).toHaveCount(0);
    await expect.poll(() => transport.controls.map((event) => event.type)).toContain("end");
    expect(await page.evaluate(() => (window as BrowserFixture).voiceTestTracks[0]?.readyState)).toBe("ended");
  });

  test("uploads valid 16 kHz PCM WAV multipart with an utterance and locale", async ({ page }) => {
    const calls = await ready(page);
    await turnMode(page);
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    await expect(page.getByText("Fictional voice transcript")).toBeVisible();
    const turn = call(calls, "/voice/message")[0]!;
    const offset = turn.raw.indexOf("RIFF");
    expect(offset).toBeGreaterThan(0);
    expect(turn.raw.toString("ascii", offset + 8, offset + 12)).toBe("WAVE");
    expect(turn.raw.readUInt16LE(offset + 22)).toBe(1);
    expect(turn.raw.readUInt32LE(offset + 24)).toBe(16000);
    expect(turn.raw.readUInt16LE(offset + 34)).toBe(16);
    expect(turn.raw.toString()).toContain('name="language_hint"\r\n\r\nen');
    expect(turn.raw.toString()).toContain(voiceSession);
    expect(utterance(turn)).toBe(turn.key);
    expect(call(calls, "/voice/session")[0]?.json()).toEqual({ language: "en" });
  });

  test("retries the same WAV, utterance and session after a transient failure", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /voice/message": (route) => ++count === 1
      ? fail(route, 503, "MODEL_UNAVAILABLE", true) : ok(route, voiceReply) });
    await turnMode(page);
    await record(page);
    await expect(button(page, micName)).toBeDisabled();
    await button(page, "Retry voice turn").click();
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    const [first, second] = call(calls, "/voice/message");
    expect(utterance(first!)).toBe(utterance(second!));
    for (const packet of [first!, second!]) expect(packet.raw.toString()).toContain(voiceSession);
    function wave(packet: Packet) {
      const offset = packet.raw.indexOf("RIFF");
      return packet.raw.subarray(offset, offset + packet.raw.readUInt32LE(offset + 4) + 8);
    }
    expect(wave(first!).equals(wave(second!))).toBe(true);
    expect(call(calls, "/voice/session")).toHaveLength(1);
  });

  test("preserves retriable turn data when the speech provider returns HTTP 200", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /voice/message": (route) => ++count === 1
      ? ok(route, { ...voiceReply, status: "text_only", retryable: true, transcription: { status: "error", text: "" } })
      : ok(route, voiceReply) });
    await turnMode(page);
    await record(page);
    await button(page, "Retry voice turn").click();
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    expect(call(calls, "/voice/message")[0]?.key).toBe(call(calls, "/voice/message")[1]?.key);
  });

  test("can discard a failed recording and start a new utterance", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /voice/message": (route) => ++count === 1
      ? fail(route, 503, "STORAGE_UNAVAILABLE", true) : ok(route, voiceReply) });
    await turnMode(page);
    await record(page);
    await button(page, "Discard recording").click();
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    expect(call(calls, "/voice/message")[0]?.key).not.toBe(call(calls, "/voice/message")[1]?.key);
  });

  test("opens a fresh session after the backend rejects an expired voice session", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /voice/message": (route) => ++count === 1
      ? fail(route, 404, "NOT_FOUND") : ok(route, voiceReply) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText("This voice session ended. Start again or use Text.")).toBeVisible();
    await expect(button(page, "Retry voice turn")).toHaveCount(0);
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    expect(call(calls, "/voice/session")).toHaveLength(2);
  });

  test("offers another recording when speech recognition returns no speech", async ({ page }) => {
    await ready(page, { "POST /voice/message": (route) => ok(route, { ...voiceReply,
      status: "no_speech", speakable: { first: "", more: [] }, transcription: { status: "no_speech", text: "" },
    }) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText("No speech was detected. Try another recording or use Text.")).toBeVisible();
    await expect(button(page, micName)).toBeEnabled();
    await expect(button(page, "Retry voice turn")).toHaveCount(0);
    await expect(button(page, "Approve change")).toHaveCount(0);
  });

  test("synthesizes chunk zero on repeat, uses its cache and requests the next chunk", async ({ page }) => {
    const calls = await ready(page);
    await turnMode(page);
    await record(page);
    await expect(button(page, "Repeat")).toBeEnabled();
    expect(call(calls, "/voice/synthesize")).toHaveLength(0);
    await button(page, "Repeat").click();
    await expect(page.getByText("Playing reply…")).toBeVisible();
    await button(page, "Repeat").click();
    await expect(page.getByText("Playing reply…")).toBeVisible();
    expect(call(calls, "/voice/synthesize")).toHaveLength(1);
    await button(page, "Hear more").click();
    await expect.poll(() => call(calls, "/voice/synthesize").length).toBe(2);
    expect(call(calls, "/voice/synthesize").map((packet) => packet.json())).toEqual(
      [0, 1].map((chunk_index) => ({ session_id: voiceSession, response_id: responseId, chunk_index, allow_experimental: false })),
    );
  });

  test("preserves the reply text when synthesis returns text_only", async ({ page }) => {
    await ready(page, { "POST /voice/synthesize": (route) => ok(route, { status: "text_only", audio: null }) });
    await turnMode(page);
    await record(page);
    await button(page, "Repeat").click();
    await expect(page.getByText("Audio playback is unavailable. Read the reply or try Repeat.")).toBeVisible();
    await expect(page.getByText(voiceReply.text)).toBeVisible();
  });

  test("honors quiet mode even with backend autoplay enabled", async ({ page }) => {
    const calls = await ready(page, { "GET /voice/preferences": (route) => ok(route, preferences(true, true)) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    await expect(button(page, "Repeat")).toBeDisabled();
    expect(call(calls, "/voice/synthesize")).toHaveLength(0);
  });

  test("autoplays the first chunk when the worker enabled autoplay", async ({ page }) => {
    const calls = await ready(page, { "GET /voice/preferences": (route) => ok(route, preferences(false, true)) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText("Playing reply…")).toBeVisible();
    expect(call(calls, "/voice/synthesize")[0]?.json().chunk_index).toBe(0);
  });

  test("interrupts a specific turn-based reply by response ID", async ({ page }) => {
    const calls = await ready(page);
    await turnMode(page);
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    await button(page, "Interrupt").click();
    await expect.poll(() => call(calls, "/voice/interrupt")[0]?.json()).toEqual({
      session_id: voiceSession, response_id: responseId,
    });
    await expect(button(page, "Repeat")).toBeDisabled();
  });

  test("ends a turn-based session and clears the cached reply", async ({ page }) => {
    const calls = await ready(page);
    await turnMode(page);
    await record(page);
    await expect(button(page, "Repeat")).toBeEnabled();
    await button(page, "End call").click();
    await expect.poll(() => call(calls, "/voice/end")[0]?.json()).toEqual({ session_id: voiceSession });
    await expect(button(page, "Repeat")).toBeDisabled();
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
  });

  test("retries ending the same session after a server error", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /voice/end": (route) => ++count === 1
      ? fail(route, 503, "STORAGE_UNAVAILABLE", true) : ok(route, { session_id: voiceSession, ended: true }) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText(voiceReply.text)).toBeVisible();
    await button(page, "End call").click();
    await button(page, "Retry").click();
    await expect(page.getByText("Ready to start", { exact: true })).toBeVisible();
    expect(call(calls, "/voice/end").map((item) => item.json())).toEqual([
      { session_id: voiceSession }, { session_id: voiceSession },
    ]);
  });

  test("speaks the wage readback and waits for explicit approval with its exact ID", async ({ page }) => {
    const summary = "Server summary for fictional wage.";
    const calls = await ready(page, {
      "GET /voice/preferences": (route) => ok(route, preferences(false, true)),
      "POST /voice/message": (route) => ok(route, {
        ...voiceReply, status: "needs_confirmation", pending_confirmation: pending(),
        confirmation_readback: summary, financial_readback: readback,
        speakable: { first: summary, more: [] },
      }),
    });
    await turnMode(page);
    await record(page);
    await expect(page.getByText(summary)).toBeVisible();
    await expect(page.getByText("825.50", { exact: true })).toBeVisible();
    await expect(page.getByText("Playing reply…")).toBeVisible();
    expect(call(calls, "/voice/synthesize")).toHaveLength(1);
    expect(call(calls, "/voice/confirm-action")).toHaveLength(0);
    await button(page, "Approve change").click();
    await expect(page.getByText("Voice decision accepted by the test backend.")).toBeVisible();
    const packet = call(calls, "/voice/confirm-action")[0];
    expect(packet?.json()).toEqual({ session_id: voiceSession, confirmation_id: confirmationId,
      transcript: "yes", utterance_id: packet?.key });
    expect(call(calls, "/agent/confirm")).toHaveLength(0);
  });

  test("blocks ambiguous employer approval while allowing explicit decline", async ({ page }) => {
    const calls = await ready(page, { "POST /voice/message": (route) => ok(route, {
      ...voiceReply, pending_confirmation: pending(), review_flags: ["select_employer"],
    }) });
    await turnMode(page);
    await record(page);
    await expect(page.getByText("Choose the employer in a new request before approving this payment.")).toBeVisible();
    await expect(button(page, "Approve change")).toBeDisabled();
    await button(page, "Decline change").click();
    await expect(button(page, "Approve change")).toHaveCount(0);
    expect(call(calls, "/voice/confirm-action")[0]?.json().transcript).toBe("no");
  });

  test("blocks subsequent approval if the employer changed on the server", async ({ page }) => {
    const calls = await ready(page, {
      "POST /voice/message": (route) => ok(route, { ...voiceReply, pending_confirmation: pending() }),
      "POST /voice/confirm-action": (route) => ok(route, {
        status: "select_employer", text: "Review the employer selection.", speakable: { first: "", more: [] },
      }),
    });
    await turnMode(page);
    await record(page);
    await button(page, "Approve change").click();
    await expect(page.getByText("Review the employer selection.")).toBeVisible();
    await expect(button(page, "Approve change")).toBeDisabled();
    await expect(button(page, "Decline change")).toBeEnabled();
    expect(call(calls, "/voice/confirm-action")).toHaveLength(1);
  });

  test("recovers a pending proposal after a lost turn reply via session resume", async ({ page }) => {
    const calls = await ready(page, {
      "POST /voice/message": (route) => fail(route, 409, "CONFLICT", true),
      "POST /voice/session": (route, packet) => ok(route, packet.json().session_id ? {
        ...sessionData(), pending_confirmation: pending(), confirmation_readback: "Recovered exact proposal.",
        financial_readback: readback,
      } : sessionData()),
    });
    await turnMode(page);
    await record(page);
    await expect(page.getByText("Recovered exact proposal.")).toBeVisible();
    expect(call(calls, "/voice/session")[1]?.json()).toEqual({ session_id: voiceSession });
    expect(call(calls, "/voice/confirm-action")).toHaveLength(0);
    await button(page, "Decline change").click();
    await expect(page.getByText("Voice decision accepted by the test backend.")).toBeVisible();
  });

  async function selectFile(page: Page, name = "fictional-document.txt", mimeType = "text/plain", size?: number) {
    const chooser = page.waitForEvent("filechooser");
    await button(page, "Upload document").click();
    await (await chooser).setFiles({ name, mimeType, buffer: size ? Buffer.alloc(size, "a") : Buffer.from("Fictional evidence only.") });
  }

  test("waits for an explicit upload and shows success only after the vault returns an ID", async ({ page }) => {
    const calls = await ready(page);
    await selectFile(page);
    await expect(page.getByText("fictional-document.txt", { exact: true })).toBeVisible();
    expect(call(calls, "/evidence")).toHaveLength(0);
    await expect(page.getByText(/Document uploaded/)).toHaveCount(0);
    await button(page, "Send document").click();
    await expect(page.getByText("Document uploaded to your evidence vault.")).toBeVisible();
    const packet = call(calls, "/evidence")[0];
    expect(packet?.key).toBeTruthy();
    expect(packet?.raw.toString()).toContain('name="category"\r\n\r\ndocument');
    expect(packet?.raw.toString()).toContain('filename="fictional-document.txt"');
  });

  test("validates unsupported document types before any upload", async ({ page }) => {
    const calls = await ready(page);
    await selectFile(page, "fixture.zip", "application/zip");
    await expect(page.getByText("Choose a supported PDF, image, text or audio file.")).toBeVisible();
    expect(call(calls, "/evidence")).toHaveLength(0);
  });

  test("rejects a file larger than 20 MiB before any upload", async ({ page }) => {
    const calls = await ready(page);
    await selectFile(page, "oversized-fixture.txt", "text/plain", 20 * 1024 * 1024 + 1);
    await expect(page.getByText("Choose a file up to 20 MB.")).toBeVisible();
    expect(call(calls, "/evidence")).toHaveLength(0);
  });

  test("surfaces the evidence consent error without showing upload success", async ({ page }) => {
    await ready(page, { "POST /evidence": (route) => fail(route, 403, "CONSENT_REQUIRED") });
    await selectFile(page);
    await button(page, "Send document").click();
    await expect(page.getByText("This request needs consent in Privacy settings.")).toBeVisible();
    await expect(page.getByText(/Document uploaded/)).toHaveCount(0);
  });

  test("does not report success when the evidence envelope lacks an ID", async ({ page }) => {
    await ready(page, { "POST /evidence": (route) => ok(route, {}, 201) });
    await selectFile(page);
    await button(page, "Send document").click();
    await expect(button(page, "Retry upload")).toBeVisible();
    await expect(page.getByText(/Document uploaded/)).toHaveCount(0);
  });

  test("retries an upload with its original idempotency key", async ({ page }) => {
    let count = 0;
    const calls = await ready(page, { "POST /evidence": (route) => ++count === 1
      ? fail(route, 503, "STORAGE_UNAVAILABLE", true) : ok(route, { evidence_id: "test-evidence" }, 201) });
    await selectFile(page);
    await button(page, "Send document").click();
    await button(page, "Retry upload").click();
    await expect(page.getByText("Document uploaded to your evidence vault.")).toBeVisible();
    expect(call(calls, "/evidence")[0]?.key).toBe(call(calls, "/evidence")[1]?.key);
  });

  test("cancels the waiting upload and can safely retry with its original key", async ({ page }) => {
    let count = 0;
    let finishFirst!: () => void;
    const first = new Promise<void>((resolve) => { finishFirst = resolve; });
    const calls = await ready(page, { "POST /evidence": async (route) => {
      if (++count === 1) await first;
      await ok(route, { evidence_id: "test-evidence" }, 201).catch(() => undefined);
    } });
    await selectFile(page);
    await button(page, "Send document").click();
    await expect(page.getByText("Uploading document…")).toBeVisible();
    await expect.poll(() => count).toBe(1);
    await button(page, "Cancel upload").click();
    await expect(page.getByText("Uploading document…")).toHaveCount(0);
    await expect(page.getByText(/Document uploaded/)).toHaveCount(0);
    finishFirst();
    await button(page, "Send document").click();
    await expect(page.getByText("Document uploaded to your evidence vault.")).toBeVisible();
    expect(call(calls, "/evidence")[0]?.key).toBe(call(calls, "/evidence")[1]?.key);
  });

  for (const [screen, label] of [["diary", "Tap to Speak with HaqMera"], ["rights", "Ask About My Rights"]] as const) {
    test(`opens the real assistant from the ${screen} MiniAssistant without starting a mic`, async ({ page }) => {
      await installSession(page);
      const calls = await mockApi(page);
      await enter(page, screen);
      await button(page, label).click();
      await expect(button(page, micName)).toBeVisible();
      expect(await page.evaluate(() => (window as BrowserFixture).voiceTestMicCalls)).toBe(0);
      await type(page, "Explain a fictional work question.");
      await expect(page.getByText(agentReply.message)).toBeVisible();
      expect(call(calls, "/assistant/message")).toHaveLength(1);
    });
  }
});

async function disposableAccount(request: APIRequestContext, run: (data: SmokeRequest) => Promise<void>) {
  const firebaseKey = process.env.EXPO_PUBLIC_FIREBASE_API_KEY ??
    /^EXPO_PUBLIC_FIREBASE_API_KEY=(\S+)$/m.exec(readFileSync(resolve(__dirname, "../.env.local"), "utf8"))?.[1];
  if (!firebaseKey) throw new Error("Firebase public key is missing.");
  const signUp = await request.post("https://identitytoolkit.googleapis.com/v1/accounts:signUp", {
    params: { key: firebaseKey }, data: {
      email: `smoke-${randomUUID()}@example.com`, password: `Aa1!${randomUUID()}`, returnSecureToken: true,
    }, maxRetries: 0, timeout: 10000,
  }).catch(() => { throw new Error("Firebase sign-up request failed."); });
  expect(signUp.status(), "Firebase sign-up").toBe(200);
  const { idToken } = await signUp.json() as { idToken: string };
  const headers = { Authorization: `Bearer ${idToken}` };
  try {
    await run(async (method, path, body, { status = 200, key } = {}) => {
      const nextHeaders: Record<string, string> = { ...headers };
      if (key) nextHeaders["Idempotency-Key"] = key;
      const response = await request.fetch(`/api/v1${path}`, { method, headers: nextHeaders,
        data: body, maxRetries: 0, timeout: 12000,
      }).catch(() => { throw new Error(`${method} ${path} request failed.`); });
      expect(response.status(), `${method} ${path}`).toBe(status);
      const envelope = await response.json();
      expect(envelope.ok).toBe(true);
      return envelope.data;
    });
  } finally {
    let deleted = false;
    for (let attempt = 0; attempt < 3 && !deleted; attempt++) {
      const result = await request.delete("/api/v1/account", { headers, data: { confirmation: "DELETE MY ACCOUNT" },
        timeout: 15000 }).catch(() => null);
      if (result?.ok()) {
        const envelope = await result.json();
        deleted = envelope.ok === true && envelope.data?.auth_account_deleted === true;
      }
    }
    expect(deleted, "The smoke account and backend data must be deleted").toBe(true);
  }
}

type SmokeRequest = <T>(method: "GET" | "POST" | "PATCH", path: string, body?: object,
  options?: { status?: number; key?: string }) => Promise<T>;

test.describe("Voice proxy live smoke", () => {
  test.skip(!smoke, "Opt in with HAQMERA_VOICE_SMOKE=1 and the local proxy.");
  test.describe.configure({ timeout: 120_000 });

  test("round trips voice preferences and a turn-based session with a disposable Firebase account", async ({ request }) => {
    await disposableAccount(request, async (data) => {
      type Settings = { preferences: { language: string; quiet_mode: boolean } };
      const current = await data<Settings>("GET", "/voice/preferences");
      expect(current.preferences.language).toBe("ur");
      const updated = await data<Settings>("PATCH", "/voice/preferences", { quiet_mode: true });
      expect(updated.preferences.quiet_mode).toBe(true);
      const session = await data<{ session_id: string }>("POST", "/voice/session", { language: "en" }, { key: randomUUID() });
      expect(session.session_id).toMatch(/^[a-f0-9]{32}$/);
      const resumed = await data<{ session_id: string }>("POST", "/voice/session", { session_id: session.session_id });
      expect(resumed.session_id).toBe(session.session_id);
      const ended = await data<{ ended: boolean }>("POST", "/voice/end", { session_id: session.session_id });
      expect(ended.ended).toBe(true);
    });
  });

  test("commits exactly one fictional wage after explicit voice approval with zero model calls", async ({ request }) => {
    await disposableAccount(request, async (data) => {
      await data("PATCH", "/profile/consents", { consents: { store_employment_details: true, store_wage_records: true } });
      const job = await data<{ employment_id: string }>("POST", "/employment", {
        occupation: "Fictional workshop hand", wage_amount_pkr: "1000.00", wage_period: "daily",
      }, { status: 201, key: randomUUID() });
      const { session_id } = await data<{ session_id: string }>("POST", "/voice/session", { language: "en" }, { key: randomUUID() });
      const utterance_id = randomUUID();
      const amount_pkr = "825.50";
      type Proposal = { status: string; pending_confirmation: { confirmation_id: string };
        financial_readback: { amount_pkr: string }[]; assistant: { execution: { model_calls: number } } };
      const proposal = await data<Proposal>("POST", "/voice/message", {
        session_id, utterance_id, language_hint: "en", action: "DAILY_WAGE_RECORD", action_payload: { record: {
          kind: "payment", payment_type: "wage", amount_pkr, work_date: "today", payment_date: "today",
          employment_id: job.employment_id,
        } },
      }, { key: utterance_id });
      expect(proposal.status).toBe("needs_confirmation");
      expect(proposal.assistant.execution.model_calls).toBe(0);
      expect(proposal.financial_readback[0]?.amount_pkr).toMatch(/^825\.50?$/);
      const recordsPath = "/diary/records?kind=payment";
      expect(await data("GET", recordsPath)).toEqual([]);
      const key = randomUUID();
      const decision = { session_id, confirmation_id: proposal.pending_confirmation.confirmation_id,
        transcript: "yes", utterance_id: key };
      for (let attempt = 0; attempt < 2; attempt++) {
        const result = await data<{ status: string }>("POST", "/voice/confirm-action", decision, { key });
        expect(result.status).toBe("resolved");
      }
      const records = await data<{ amount_pkr: string }[]>("GET", recordsPath);
      expect(records).toHaveLength(1);
      expect(records[0]?.amount_pkr).toMatch(/^825\.50?$/);
      await data("POST", "/voice/end", { session_id });
    });
  });
});
