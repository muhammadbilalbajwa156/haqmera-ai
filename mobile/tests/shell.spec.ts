import { expect, test, type Page, type Route } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

const today = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Karachi",
}).format(new Date());
const createdAt = `${today}T09:00:00Z`;
const preferences = {
  language: "en",
  language_confirmed: true,
  quiet_mode: false,
  auto_greeting: true,
  greeting_frequency: "once_per_day",
  assistant_voice: "female",
  accessibility_mode: "low_literacy",
  text_size: "large",
  script: "native",
  voice_first: true,
  listening_timeout_seconds: 8,
};
const alert = {
  alert_id: "alert-123456",
  status: "active",
  title: "Wage needs review",
  message: "Check the saved work and payment amounts.",
  actions: [
    { action: "open_diary", label: "Review in diary" },
    { action: "dispute_help", label: "Get help with this dispute" },
  ],
  record_ids: ["record-123456"],
  created_at: createdAt,
};
const notification = {
  notification_id: "notice-123456",
  source_id: alert.alert_id,
  delivery_key: "delivery-alert-1",
  source: "alert",
  message_key: "underpayment",
  title: "Payment alert",
  body: "Review the pay record.",
  read: false,
  created_at: createdAt,
  params: {},
};
const reminderNotice = {
  ...notification,
  notification_id: "notice-234567",
  delivery_key: "delivery-case-2",
  source: "reminder",
  source_id: "reminder-1234",
  message_key: "case_follow_up",
  title: "Case follow-up",
  body: "Review your case.",
};
const diary = {
  record_id: "record-123456",
  work_date: today,
  payment_date: today,
  kind: "payment",
  amount_pkr: "721.25",
};
const caseUpdate = {
  case_id: "case-123456",
  category: "unpaid_wages",
  internal_status: "awaiting_user",
  external_status: "not_submitted",
  updated_at: createdAt,
};
const job = {
  employment_id: "job-123456",
  is_primary: true,
  status: "active",
  occupation: "Tailor",
  wage_amount_pkr: "900",
  hours_per_day: "7",
  payment_schedule: "daily",
};
const emptyWages = {
  has_records: false,
  status: "complete",
  totals: {
    expected_pkr: null,
    received_pkr: "0",
    outstanding_pkr: null,
    days_worked: 0,
  },
  series: [],
};
const analyzedWages = {
  has_records: true,
  status: "complete",
  totals: {
    expected_pkr: "900",
    received_pkr: "721.25",
    outstanding_pkr: "178.75",
    days_worked: 1,
  },
  series: [
    {
      period_start: today,
      expected_pkr: "900",
      received_pkr: "721.25",
      outstanding_pkr: "178.75",
      underpaid_days: 1,
    },
  ],
};
const messages = {
  reason: "ok",
  text: "Welcome back, Test Worker.",
  speak: false,
  fallback_prompt: "Tap to hear your summary",
  recommendations: [],
};
const langOptions = [
  { value: "ur", label: "اردو" },
  { value: "en", label: "English" },
  { value: "pa", label: "پنجابی" },
];
const tour = {
  state: "not_started",
  current_index: 0,
  steps: [
    {
      index: 0,
      title: "Keeping track of your pay",
      text: "Your diary can track wages.",
      action: null,
    },
    {
      index: 1,
      title: "Your work records",
      text: "Open your diary to see work records.",
      action: { action: "records", label: "Open work records" },
    },
  ],
};
type TurnFixture = {
  status: string;
  step: string;
  question: string;
  acknowledgement?: string | null;
  heard?: string | null;
  review_decision?: "approve" | "change" | null;
  speak_text: string;
  input_kind: string;
  options: { value: string; label: string }[];
  optional: boolean;
  answered: number;
  total: number;
  summary: Record<string, unknown>;
  understood: Record<string, unknown>;
  error: string | null;
  localisation: { language: string; direction: string; font_hint: string };
};
function turn(values: Partial<TurnFixture> = {}): TurnFixture {
  return {
    status: "in_progress",
    step: "name",
    question: "What is your name?",
    speak_text: values.question ?? "What is your name?",
    input_kind: "text",
    options: [],
    optional: false,
    answered: 0,
    total: 11,
    summary: {},
    error: null,
    understood: {},
    localisation: { language: "en", direction: "ltr", font_hint: "latin" },
    ...values,
  };
}
const languageTurn = turn({
  status: "not_started",
  step: "language",
  question: "Which language?",
  options: langOptions,
  input_kind: "choice",
});
const completed = turn({
  status: "completed",
  step: "review",
  question: "Your profile is saved.",
  input_kind: "confirm",
  answered: 11,
});
const review = turn({
  ...completed,
  status: "awaiting_confirmation",
  question: "Review your answers.",
  summary: { Name: "Test Worker", Wage: "900 PKR" },
});
type Call = {
  method: string;
  path: string;
  query: URLSearchParams;
  headers: Record<string, string>;
  body: any;
};
type Handler = (call: Call, route: Route) => Promise<unknown> | unknown;
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const envelope = (data: unknown, error: unknown = null) => ({
  ok: !error,
  data,
  error,
  request_id: "fictional-request",
  schema_version: "1.0",
});
const ok = (route: Route, data: unknown, headers?: Record<string, string>) =>
  route.fulfill({ json: envelope(data), headers });
const fail = (route: Route, status = 503, code = "STORAGE_UNAVAILABLE") =>
  route.fulfill({
    status,
    json: envelope(null, {
      code,
      message: "Backend error.",
      retryable: status >= 500,
    }),
  });
function sessionToken(claims = {}) {
  return `fake.${Buffer.from(JSON.stringify(claims)).toString("base64url")}.fake`;
}

async function mock(
  page: Page,
  opts: {
    signedIn?: boolean;
    claims?: Record<string, boolean>;
    expiresAt?: number;
    state?: TurnFixture;
    handlers?: Record<string, Handler>;
    prefs?: Partial<typeof preferences>;
    wageConsent?: boolean;
  } = {},
) {
  const optsPrefs = { ...preferences, ...opts.prefs };
  const token = sessionToken(opts.claims);
  const calls: Call[] = [];
  const authCalls: { action: string; body: any }[] = [];
  await page.addInitScript(
    ({ keep, token, expiresAt }) => {
      if (keep && !localStorage.getItem("test-session-seeded")) {
        localStorage.setItem("test-session-seeded", "1");
        localStorage.setItem(
          "haqmera.auth.v1",
          JSON.stringify({
            uid: "test-worker",
            email: "worker@example.com",
            idToken: token,
            refreshToken: "mock-refresh",
            expiresAt,
          }),
        );
      }
    },
    {
      keep: opts.signedIn !== false,
      token,
      expiresAt: opts.expiresAt ?? Date.now() + 1200000,
    },
  );
  await page.route(
    "https://identitytoolkit.googleapis.com/v1/accounts:*",
    (route) => {
      const url = new URL(route.request().url());
      const action = url.pathname.split(":").at(-1)!;
      const body = route.request().postDataJSON();
      authCalls.push({ action, body });
      if (body.password === "incorrect-password")
        return route.fulfill({
          status: 400,
          json: { error: { message: "INVALID_LOGIN_CREDENTIALS" } },
        });
      if (body.email === "duplicate@example.com")
        return route.fulfill({
          status: 400,
          json: { error: { message: "EMAIL_EXISTS" } },
        });
      if (body.email === "unknown@example.com" && action === "sendOobCode")
        return route.fulfill({
          status: 400,
          json: { error: { message: "EMAIL_NOT_FOUND" } },
        });
      if (action === "sendOobCode") return route.fulfill({ json: {} });
      return route.fulfill({
        json: {
          localId: "test-worker",
          email: body.email,
          idToken: token,
          refreshToken: "mock-refresh",
          expiresIn: "3600",
        },
      });
    },
  );
  await page.route("https://securetoken.googleapis.com/v1/token?*", (route) => {
    authCalls.push({ action: "refresh", body: route.request().postData() });
    return route.fulfill({
      json: {
        user_id: "test-worker",
        id_token: token + "-refreshed",
        refresh_token: "mock-refresh",
        expires_in: "3600",
      },
    });
  });
  await page.route("**/api/v1/**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const method = req.method();
    const path = url.pathname.replace("/api/v1", "");
    const call = {
      method,
      path,
      query: url.searchParams,
      headers: req.headers(),
      body: req.headers()["content-type"]?.includes("application/json")
        ? req.postDataJSON()
        : req.postData(),
    };
    calls.push(call);
    const handler = opts.handlers?.[`${method} ${path}`];
    if (handler) return handler(call, route);
    switch (`${method} ${path}`) {
      case "GET /preferences":
        return ok(route, {
          preferences: optsPrefs,
          localisation: turn().localisation,
        });
      case "GET /voice/preferences":
        return ok(route, { preferences: optsPrefs, autoplay: true });
      case "PATCH /preferences":
        Object.assign(optsPrefs, call.body);
        return ok(route, {
          preferences: optsPrefs,
          localisation: turn().localisation,
        });
      case "GET /profile":
        return ok(
          route,
          {
            display_name: "Test Worker",
            version: 2,
            onboarding_completed: true,
            consents: {
              store_wage_records: opts.wageConsent !== false,
              store_profile_details: true,
              store_employment_details: true,
            },
            employment: { occupation: "Tailor" },
          },
          { ETag: '"2"' },
        );
      case "GET /employment":
        return ok(route, [job]);
      case "GET /onboarding/status":
        return ok(route, opts.state ?? completed, { ETag: '"2"' });
      case "POST /onboarding/start":
        return ok(
          route,
          call.body.language
            ? turn()
            : { ...languageTurn, status: "in_progress" },
          { ETag: '"3"' },
        );
      case "POST /assistant/greeting":
        return ok(route, messages);
      case "GET /assistant/tour":
        return ok(route, tour);
      case "GET /wages/analysis":
        return ok(route, emptyWages);
      case "GET /diary/records":
        return ok(route, []);
      case "GET /wages":
        return ok(route, []);
      case "GET /cases":
        return ok(route, []);
      case "GET /alerts":
        return ok(route, []);
      case "GET /notifications":
        return ok(route, []);
      case "GET /reminders":
        return ok(route, []);
      case "GET /dev/observability/summary":
      case "GET /dev/traces/recent":
        return ok(route, []);
      default:
        return fail(route, 404, "NOT_FOUND");
    }
  });
  return { calls, authCalls };
}
async function open(page: Page, screen?: string) {
  await page.goto(screen ? `/?screen=${screen}&lang=en` : "/?lang=en");
}
async function signIn(
  page: Page,
  password = "fictional-password",
  email = "worker@example.com",
) {
  await page.getByLabel("Email address", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await button(page, "Sign in").click();
}
// The restored onboarding screen opens the current question (or the review) from "Confirm & Continue".
async function openQuestion(page: Page) {
  const manual = button(page, "Type or choose instead");
  const continueButton = button(page, "Confirm & Continue");
  await expect(manual.or(continueButton).first()).toBeVisible();
  if (!(await manual.isVisible())) {
    await continueButton.click({ timeout: 2000 }).catch(async (error) => {
      if (!(await manual.isVisible())) throw error;
    });
  }
  await manual.click();
}
async function goReview(page: Page) {
  await open(page, "onboarding");
  await openQuestion(page);
  await expect(button(page, "Confirm & Continue")).toBeDisabled();
}
async function requiredConsents(page: Page) {
  await button(page, "Allow storing profile details").click();
  await button(page, "Allow storing employment details").click();
}

test.describe("Welcome and authentication", () => {
  test("animates the web loading screen without the native driver warning", async ({ page }) => {
    const warnings: string[] = [];
    page.on("console", message => {
      if (message.type() === "warning" && message.text().includes("useNativeDriver")) {
        warnings.push(message.text());
      }
    });
    let releaseFonts!: () => void;
    const fonts = new Promise<void>(resolve => { releaseFonts = resolve; });
    await page.route(/\.ttf(?:\?|$)/, async route => {
      await fonts;
      await route.continue();
    });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    try {
      await page.goto("/", { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("loading-screen")).toBeVisible();
    } finally {
      releaseFonts();
    }
    await expect(page.getByTestId("loading-screen")).toHaveCount(0);
    expect(warnings).toEqual([]);
  });

  test("defaults to Urdu, RTL and the signed-out welcome", async ({ page }) => {
    const { calls } = await mock(page, { signedIn: false });
    await page.goto("/");
    await expect(button(page, "لاگ اِن یا اکاؤنٹ بنائیں")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    expect(calls).toHaveLength(0);
  });

  test("persists a Shahmukhi Punjabi choice through reload", async ({
    page,
  }) => {
    await mock(page, { signedIn: false });
    await page.goto("/");
    await button(page, "پنجابی").click();
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(button(page, "لاگ اِن کرو یا کھاتا بناؤ")).toBeVisible();
  });

  test("keeps registration and language controls reachable on a narrow phone", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await mock(page, { signedIn: false });
    await page.goto("/");
    await button(page, "پنجابی").click();
    await button(page, "کھاتا بناؤ").click();
    await expect(
      page.getByLabel("ای میل دا پتہ", { exact: true }),
    ).toBeEditable();
    await expect(page.getByLabel("پاس ورڈ", { exact: true })).toBeEditable();
  });

  test("speaks a welcome in the chosen language on the sign-in screen", async ({
    page,
  }) => {
    const { calls } = await mock(page, { signedIn: false });
    await page.addInitScript(() => {
      HTMLMediaElement.prototype.play = function () {
        (window as unknown as { played: string[] }).played = [
          ...((window as unknown as { played?: string[] }).played ?? []),
          this.src,
        ];
        return Promise.resolve();
      };
    });
    await page.goto("/");
    await button(page, "پنجابی").click();
    await button(page, "لاگ اِن کرو یا کھاتا بناؤ").click();
    await expect(page.getByText("حق میرا وچ جی آیاں نوں", { exact: false })).toBeVisible();
    await expect
      .poll(() => page.evaluate(() => ((window as unknown as { played?: string[] }).played ?? [])
        .filter((source) => source.includes("/voice/welcome-"))))
      .toEqual([expect.stringContaining("/voice/welcome-pa.mp3")]);
    await expect(button(page, "روکو")).toBeVisible();
    expect(calls).toHaveLength(0);
  });

  test("English changes the document direction to LTR", async ({ page }) => {
    await mock(page, { signedIn: false });
    await page.goto("/");
    await button(page, "انگریزی").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await expect(button(page, "Sign in / Register")).toBeVisible();
  });

  for (const target of ["home", "notifications", "observatory", "complaints"]) {
    test(`protects the ${target} deep link before authentication`, async ({
      page,
    }) => {
      const { calls } = await mock(page, { signedIn: false });
      await open(page, target);
      await expect(button(page, "Sign in")).toBeVisible();
      expect(calls).toHaveLength(0);
    });
  }

  test("successful login restores an intended notifications route", async ({
    page,
  }) => {
    const { authCalls, calls } = await mock(page, { signedIn: false });
    await open(page, "notifications");
    await signIn(page);
    await expect(
      page.getByText("No notifications.", { exact: true }),
    ).toBeVisible();
    expect(authCalls.map(({ action }) => action)).toEqual([
      "signInWithPassword",
    ]);
    expect(
      calls.every(
        ({ headers }) => headers.authorization === `Bearer ${sessionToken()}`,
      ),
    ).toBe(true);
  });

  test("registers with Firebase and seeds new onboarding in the chosen language", async ({
    page,
  }) => {
    const { calls, authCalls } = await mock(page, {
      signedIn: false,
      state: languageTurn,
    });
    await open(page);
    await button(page, "Create account").click();
    await page
      .getByLabel("Email address", { exact: true })
      .fill("worker@example.com");
    await page
      .getByLabel("Password", { exact: true })
      .fill("fictional-password");
    await button(page, "Create account").click();
    await openQuestion(page);
    await expect(
      page.getByText("What is your name?", { exact: true }),
    ).toBeVisible();
    expect(authCalls[0]?.action).toBe("signUp");
    const start = calls.find(({ path }) => path === "/onboarding/start");
    expect(start?.body).toEqual({ language: "en" });
    expect(start?.headers["idempotency-key"]).toBeTruthy();
  });

  test("keeps sign-in available after invalid Firebase credentials", async ({
    page,
  }) => {
    await mock(page, { signedIn: false });
    await open(page, "login");
    await signIn(page, "incorrect-password");
    await expect(
      page.getByText("Sign-in failed. Check your email and password."),
    ).toBeVisible();
    await expect(page.getByLabel("Email address", { exact: true })).toHaveValue(
      "worker@example.com",
    );
    await expect(button(page, "Forgot password?")).toBeVisible();
  });

  test("rejects an invalid email without a provider request", async ({
    page,
  }) => {
    const { authCalls } = await mock(page, { signedIn: false });
    await open(page, "login");
    await signIn(page, "fictional-password", "bad-email");
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    expect(authCalls).toHaveLength(0);
  });

  test("blocks too-short registration passwords locally", async ({ page }) => {
    const { authCalls } = await mock(page, { signedIn: false });
    await open(page);
    await button(page, "Create account").click();
    await page
      .getByLabel("Email address", { exact: true })
      .fill("worker@example.com");
    await page.getByLabel("Password", { exact: true }).fill("short");
    await button(page, "Create account").click();
    await expect(
      page.getByText("Use at least 6 characters for your password."),
    ).toBeVisible();
    expect(authCalls).toHaveLength(0);
  });

  test("shows the duplicate-address registration error", async ({ page }) => {
    await mock(page, { signedIn: false });
    await open(page);
    await button(page, "Create account").click();
    await page
      .getByLabel("Email address", { exact: true })
      .fill("duplicate@example.com");
    await page
      .getByLabel("Password", { exact: true })
      .fill("fictional-password");
    await button(page, "Create account").click();
    await expect(
      page.getByText("An account already uses this email address."),
    ).toBeVisible();
  });

  for (const address of ["worker@example.com", "unknown@example.com"]) {
    test(`uses the same password-reset notice for ${address === "worker@example.com" ? "an existing" : "an unknown"} address`, async ({
      page,
    }) => {
      const { authCalls } = await mock(page, { signedIn: false });
      await open(page, "login");
      await button(page, "Forgot password?").click();
      await page.getByLabel("Email address", { exact: true }).fill(address);
      await button(page, "Send password reset").click();
      await expect(
        page.getByText(
          "If this address can receive a reset email, check your inbox.",
        ),
      ).toBeVisible();
      expect(authCalls[0]?.body.requestType).toBe("PASSWORD_RESET");
    });
  }

  test("accepts a weak onboarding ETag from a compressing proxy", async ({
    page,
  }) => {
    await mock(page, {
      handlers: {
        "GET /onboarding/status": (_call, route) =>
          ok(route, completed, { ETag: 'W/"13"' }),
      },
    });
    await open(page, "home");
    await expect(page.getByText(messages.text, { exact: true })).toBeVisible();
    await expect(page.getByText("Profile setup unavailable.")).toHaveCount(0);
  });

  test("restores a persisted signed-in account on reload", async ({ page }) => {
    await mock(page);
    await open(page, "home");
    await expect(page.getByText(messages.text, { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByText(messages.text, { exact: true })).toBeVisible();
    await expect(button(page, "Sign in")).toHaveCount(0);
  });

  test("coalesces concurrent refreshes for an expiring session", async ({
    page,
  }) => {
    const { authCalls, calls } = await mock(page, { expiresAt: 1 });
    await open(page, "home");
    await expect(page.getByText(messages.text, { exact: true })).toBeVisible();
    expect(authCalls.filter(({ action }) => action === "refresh")).toHaveLength(
      1,
    );
    expect(
      calls.find(({ path }) => path === "/onboarding/status")?.headers
        .authorization,
    ).toBe(`Bearer ${sessionToken()}-refreshed`);
  });

  test("returns to login after a refreshed token is also rejected", async ({
    page,
  }) => {
    const { authCalls } = await mock(page, {
      handlers: {
        "GET /onboarding/status": (_, route) =>
          fail(route, 401, "UNAUTHENTICATED"),
      },
    });
    await open(page, "home");
    await expect(button(page, "Sign in")).toBeVisible();
    expect(authCalls.filter(({ action }) => action === "refresh")).toHaveLength(
      1,
    );
    await expect(page.getByText(messages.text)).toHaveCount(0);
  });

  test("logout clears the protected session and welcome cannot reveal former dashboard data", async ({
    page,
  }) => {
    await mock(page);
    await open(page, "settings");
    await button(page, "Log Out").click();
    // The merged Settings screen uses the Money module's account dialog.
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Log Out", exact: true })
      .click();
    await expect(button(page, "Sign in / Register")).toBeVisible();
    expect(
      await page.evaluate(() => localStorage.getItem("haqmera.auth.v1")),
    ).toBeNull();
    await open(page, "home");
    await expect(button(page, "Sign in")).toBeVisible();
  });
});

test.describe("Guided onboarding and tour", () => {
  test("resumes an in-progress step and sends the exact If-Match header", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      state: turn(),
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(
            route,
            turn({
              step: "occupation",
              question: "What work do you do?",
              acknowledgement: "I saved your name.",
              answered: 1,
              understood: { name: "Test Worker" },
            }),
            { ETag: '"3"' },
          ),
      },
    });
    await open(page, "home");
    await openQuestion(page);
    await page.getByLabel("Full Name", { exact: true }).fill("Test Worker");
    await button(page, "Save answer").click();
    await expect(
      page.getByText("What work do you do?", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByText("Understood · Test Worker", { exact: true }),
    ).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond"),
    ).toMatchObject({
      body: { step: "name", text: "Test Worker" },
      headers: { "if-match": '"2"' },
    });
    expect(calls.some(({ path }) => path === "/onboarding/start")).toBe(false);
    await expect(page.getByText("I saved your name.")).toBeVisible();
    expect(calls.some(({ path }) => path === "/assistant/speech")).toBe(false);
  });

  test("requires a revision header before offering any write", async ({
    page,
  }) => {
    await mock(page, {
      handlers: { "GET /onboarding/status": (_, route) => ok(route, turn()) },
    });
    await open(page, "onboarding");
    await expect(page.getByText("Profile setup unavailable.")).toBeVisible();
    await expect(button(page, "Save answer")).toHaveCount(0);
  });

  test("reloads a conflicting draft and uses its new version on the next edit", async ({
    page,
  }) => {
    let reads = 0;
    let writes = 0;
    const { calls } = await mock(page, {
      handlers: {
        "GET /onboarding/status": (_, route) =>
          ok(route, turn(), { ETag: ++reads === 1 ? '"4"' : '"9"' }),
        "POST /onboarding/respond": (_, route) =>
          ++writes === 1
            ? fail(route, 409, "CONFLICT")
            : ok(
                route,
                turn({ step: "occupation", question: "What work do you do?" }),
                { ETag: '"10"' },
              ),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await page.getByLabel("Full Name", { exact: true }).fill("Test Worker");
    await button(page, "Save answer").click();
    await expect(
      page.getByText(
        "The draft changed. Review the current answers and try again.",
      ),
    ).toBeVisible();
    await expect(page.getByLabel("Full Name", { exact: true })).toHaveValue(
      "Test Worker",
    );
    await button(page, "Save answer").click();
    await expect(page.getByText("What work do you do?")).toBeVisible();
    expect(
      calls
        .filter(({ path }) => path === "/onboarding/respond")
        .map(({ headers }) => headers["if-match"]),
    ).toEqual(['"4"', '"9"']);
  });

  test("shows localized validation in an HTTP 200 response and retains input", async ({
    page,
  }) => {
    await mock(page, {
      state: turn(),
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(route, turn({ error: "Please enter a longer name." }), {
            ETag: '"3"',
          }),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    const name = page.getByLabel("Full Name", { exact: true });
    await name.fill("A");
    await button(page, "Save answer").click();
    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: "Please enter a longer name." }),
    ).toBeVisible();
    await expect(name).toHaveValue("A");
  });

  test("recovers a committed answer after the response was lost without resending", async ({
    page,
  }) => {
    let reads = 0;
    const { calls } = await mock(page, {
      handlers: {
        "GET /onboarding/status": (_, route) =>
          ok(
            route,
            ++reads === 1
              ? turn()
              : turn({ step: "occupation", question: "What work do you do?" }),
            { ETag: reads === 1 ? '"2"' : '"3"' },
          ),
        "POST /onboarding/respond": (_, route) => route.abort("failed"),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await page.getByLabel("Full Name", { exact: true }).fill("Test Worker");
    await button(page, "Save answer").click();
    await expect(page.getByText("What work do you do?")).toBeVisible();
    expect(
      calls.filter(({ path }) => path === "/onboarding/respond"),
    ).toHaveLength(1);
    expect(reads).toBe(2);
  });

  test("submits a choice as a structured value", async ({ page }) => {
    const { calls } = await mock(page, {
      state: { ...languageTurn, status: "in_progress" },
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(route, turn(), { ETag: '"3"' }),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await button(page, "English").click();
    await expect(page.getByLabel("Full Name", { exact: true })).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond")?.body,
    ).toEqual({ step: "language", value: "en" });
  });

  test("submits amount and pay period with normalized digits", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      state: turn({
        step: "wage",
        question: "What pay was agreed?",
        input_kind: "money",
      }),
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(route, turn({ step: "hours", question: "How many hours?" }), {
            ETag: '"3"',
          }),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await page.getByLabel("Wage amount (PKR)", { exact: true }).fill("۹۰۰.۲۵");
    await button(page, "Monthly").click();
    await button(page, "Save answer").click();
    await expect(page.getByText("How many hours?")).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond")?.body,
    ).toEqual({ step: "wage", value: { amount: "900.25", period: "monthly" } });
  });

  test("rejects a bad calendar date before it is sent", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn({
        step: "start_date",
        question: "When did work start?",
        input_kind: "date",
      }),
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await page
      .getByLabel("Start date (YYYY-MM-DD)", { exact: true })
      .fill("2026-02-30");
    await button(page, "Save answer").click();
    await expect(
      page.getByText("Enter a valid date (YYYY-MM-DD)."),
    ).toBeVisible();
    expect(calls.some(({ path }) => path === "/onboarding/respond")).toBe(
      false,
    );
  });

  test("sends weekly holidays as an array", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn({
        step: "weekly_holidays",
        input_kind: "multi_choice",
        question: "Which days are off?",
        options: [
          { value: "friday", label: "Friday" },
          { value: "sunday", label: "Sunday" },
        ],
        optional: true,
      }),
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(route, review, { ETag: '"3"' }),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await button(page, "Friday").click();
    await button(page, "Sunday").click();
    await button(page, "Save selected days").click();
    await expect(page.getByText("Review your answers.")).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond")?.body,
    ).toEqual({ step: "weekly_holidays", value: ["friday", "sunday"] });
  });

  test("skips an optional employer question via backend", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn({
        step: "employer",
        optional: true,
        question: "Who is your employer?",
      }),
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(route, review, { ETag: '"3"' }),
      },
    });
    await open(page, "onboarding");
    await openQuestion(page);
    await button(page, "Skip question").click();
    await expect(page.getByText("Review your answers.")).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond")?.body,
    ).toEqual({ step: "employer", skip: true });
  });

  test("review requires both permissions and submits optional choices explicitly", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      state: review,
      handlers: {
        "POST /onboarding/confirm": (_, route) =>
          ok(route, completed, { ETag: '"3"' }),
      },
    });
    await goReview(page);
    await button(page, "Allow storing profile details").click();
    await expect(button(page, "Confirm & Continue")).toBeDisabled();
    await button(page, "Allow storing employment details").click();
    await button(page, "Allow storing wage records").click();
    await button(page, "Confirm & Continue").click();
    await expect(page.getByText("Keeping track of your pay")).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/confirm"),
    ).toMatchObject({
      headers: { "if-match": '"2"' },
      body: {
        approved: true,
        consents: {
          store_profile_details: true,
          store_employment_details: true,
          store_wage_records: true,
          store_conversation_history: false,
        },
      },
    });
  });

  test("stays on review when the service rejects consent", async ({ page }) => {
    await mock(page, {
      state: review,
      handlers: {
        "POST /onboarding/confirm": (_, route) =>
          fail(route, 403, "CONSENT_REQUIRED"),
      },
    });
    await goReview(page);
    await requiredConsents(page);
    await button(page, "Confirm & Continue").click();
    await expect(
      page.getByText("Permission is required to save this change."),
    ).toBeVisible();
    await expect(page.getByText("Review your answers.")).toBeVisible();
  });

  test("declines a review explicitly to revise the name", async ({ page }) => {
    const { calls } = await mock(page, {
      state: review,
      handlers: {
        "POST /onboarding/confirm": (_, route) =>
          ok(route, turn(), { ETag: '"3"' }),
      },
    });
    await goReview(page);
    await button(page, "Review from the name question").click();
    await expect(page.getByLabel("Full Name", { exact: true })).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/confirm")?.body.approved,
    ).toBe(false);
  });

  test("corrects a specific earlier answer from review", async ({ page }) => {
    const { calls } = await mock(page, {
      state: review,
      handlers: {
        "POST /onboarding/respond": (_, route) =>
          ok(
            route,
            { ...review, summary: { Name: "Another Test Worker" } },
            { ETag: '"3"' },
          ),
      },
    });
    await goReview(page);
    await button(page, "Edit Information").click();
    await button(page, "Full Name").click();
    await page
      .getByLabel("Full Name", { exact: true })
      .fill("Another Test Worker");
    await button(page, "Save answer").click();
    await expect(
      page.getByText("Another Test Worker", { exact: true }),
    ).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/onboarding/respond")?.body,
    ).toEqual({ step: "name", text: "Another Test Worker" });
  });

  test("retries the onboarding bootstrap on a storage outage", async ({
    page,
  }) => {
    let reads = 0;
    await mock(page, {
      handlers: {
        "GET /onboarding/status": (_, route) =>
          ++reads === 1 ? fail(route) : ok(route, turn(), { ETag: '"2"' }),
      },
    });
    await open(page, "home");
    await expect(page.getByText("Profile setup unavailable.")).toBeVisible();
    await button(page, "Retry").click();
    await openQuestion(page);
    await expect(page.getByLabel("Full Name", { exact: true })).toBeVisible();
  });

  test("resumes a saved tour index and persists completion", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      handlers: {
        "GET /assistant/tour": (_, route) =>
          ok(route, { ...tour, current_index: 1, state: "paused" }),
        "POST /assistant/tour/progress": (_, route) =>
          ok(route, { ...tour, current_index: 1, state: "completed" }),
      },
    });
    await open(page, "settings");
    await button(page, "Replay App Tour").click();
    await expect(
      page.getByText("Your work records", { exact: true }),
    ).toBeVisible();
    await button(page, "Finish tour").click();
    await expect(button(page, "Replay App Tour")).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/assistant/tour/progress")?.body,
    ).toEqual({ action: "complete" });
  });

  test("uses the backend-confirmed tour skip, then opens the dashboard", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      state: review,
      handlers: {
        "POST /onboarding/confirm": (_, route) =>
          ok(route, completed, { ETag: '"3"' }),
        "POST /assistant/tour/progress": (_, route) =>
          ok(route, { ...tour, state: "skipped" }),
      },
    });
    await goReview(page);
    await requiredConsents(page);
    await button(page, "Confirm & Continue").click();
    await button(page, "Skip App Tour").click();
    await expect(page.getByText(messages.text, { exact: true })).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/assistant/tour/progress")?.body,
    ).toEqual({ action: "skip" });
  });
});

async function stubMicrophone(page: Page, { denied = false, rms = 0.12 } = {}) {
  await page.clock.install();
  await page.addInitScript(({ denied, rms }) => {
    const data = () => document.documentElement.dataset;
    const count = (key: string) => { data()[key] = String(Number(data()[key] ?? 0) + 1); };
    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: async () => {
          if (denied) throw new DOMException("denied", "NotAllowedError");
          count("micOpened");
          return { getTracks: () => [{ stop: () => count("micReleased") }] };
        },
      },
    });
    class Recorder {
      static isTypeSupported() { return true; }
      state = "inactive";
      ondataavailable?: (event: { data: Blob }) => void;
      onstop?: () => void;
      start() { this.state = "recording"; }
      stop() {
        this.state = "inactive";
        // A browser dispatches the final blob and stop event asynchronously.
        queueMicrotask(() => {
          this.ondataavailable?.({ data: new Blob(["mock audio"], { type: "audio/webm" }) });
          this.onstop?.();
        });
      }
    }
    class AudioContextStub {
      state = "running";
      async resume() {}
      async close() { this.state = "closed"; }
      createMediaStreamSource() { return { connect() {} }; }
      createAnalyser() {
        return {
          fftSize: 512,
          getFloatTimeDomainData(samples: Float32Array) { samples.fill(Number(data().micRms ?? rms)); },
        };
      }
    }
    Object.defineProperty(window, "MediaRecorder", { value: Recorder });
    Object.defineProperty(window, "AudioContext", { value: AudioContextStub });
  }, { denied, rms });
}

async function finishUtterance(page: Page) {
  await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
  await page.evaluate(() => { document.documentElement.dataset.micRms = "0.12"; });
  await page.clock.runFor(150);
  await page.evaluate(() => { document.documentElement.dataset.micRms = "0"; });
  await page.clock.runFor(1_300);
}

async function stubSpeechAudio(page: Page) {
  await page.addInitScript(() => {
    class AudioStub {
      onended: (() => void) | null = null;
      constructor(public src = "") {}
      async play() {
        if (this.src.startsWith("data:audio/wav") || this.src.includes("/voice/welcome-")) return;
        const data = document.documentElement.dataset;
        data.audioPlays = String(Number(data.audioPlays ?? 0) + 1);
        window.addEventListener("finish-test-speech", () => this.onended?.(), { once: true });
      }
      pause() {
        document.documentElement.dataset.audioPaused = "true";
      }
      removeAttribute() {}
    }
    Object.defineProperty(window, "Audio", { value: AudioStub });
  });
}

async function finishSpeech(page: Page, plays: number) {
  await expect(page.locator("html")).toHaveAttribute("data-audio-plays", String(plays));
  await page.evaluate(() => window.dispatchEvent(new Event("finish-test-speech")));
}

const clip = { mime_type: "audio/mpeg", audio_base64: "AA==" };
const voiceSessionHandlers: Record<string, Handler> = {
  "POST /voice/session": (_, route) =>
    ok(route, { session_id: "abcd1234abcd1234abcd1234abcd1234" }),
  "POST /voice/end": (_, route) => ok(route, {}),
  "POST /voice/synthesize": (_, route) => ok(route, { status: "ok", audio: clip }),
  "POST /assistant/speech": (_, route) => ok(route, clip),
};
const nextQuestion = turn({
  step: "occupation",
  question: "What work do you do?",
  acknowledgement: "I saved your name.",
  speak_text: "I saved your name. What work do you do?",
  heard: "Fictional Worker",
  input_kind: "choice",
  options: [{ value: "tailor", label: "Tailor" }],
  answered: 1,
});

test.describe("Onboarding conversation", () => {
  test("one tap records, submits audio with If-Match, speaks a reply and listens again", async ({ page }) => {
    let answers = 0;
    const { calls } = await mock(page, {
      handlers: {
        ...voiceSessionHandlers,
        "GET /onboarding/status": (_, route) => ok(route, turn(), { ETag: 'W/"2"' }),
        "POST /onboarding/voice": (_, route) => ++answers === 1
          ? ok(route, nextQuestion, { ETag: 'W/"3"' })
          : ok(route, turn({ step: "province", question: "Which province?", heard: "I am a tailor." }), { ETag: '"4"' }),
      },
    });
    await stubMicrophone(page);
    await stubSpeechAudio(page);
    await page.route("**/voice/bank/index.json", (route) => route.fulfill({ json: { version: 1, clips: {} } }));
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await finishSpeech(page, 1);
    await expect(button(page, "Stop")).toBeVisible();
    await finishUtterance(page);

    await expect(page.getByText("You said: Fictional Worker")).toBeVisible();
    await expect(page.getByText("I saved your name.")).toBeVisible();
    await expect(page.getByText("What work do you do?")).toBeVisible();
    await expect(page.getByText("Speaking…", { exact: true })).toBeVisible();
    await expect(button(page, "Tailor")).toHaveCount(0);
    const [first] = calls.filter(({ path }) => path === "/onboarding/voice");
    expect(first?.headers["if-match"]).toBe('"2"');
    expect(first?.headers["content-type"]).toContain("multipart/form-data");
    expect(first?.body).toContain('name="audio"; filename="answer.webm"');
    expect(first?.body).toContain("mock audio");
    expect(first?.body).toMatch(/name="step"\r\n\r\nname\r\n/);
    expect(calls.find(({ path }) => path === "/assistant/speech")?.body)
      .toEqual({ source: "onboarding_question", allow_experimental: true });
    await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "1");
    await expect(page.locator("html")).toHaveAttribute("data-mic-released", "1");

    await finishSpeech(page, 2);
    expect(calls.find(({ path }) => path === "/voice/synthesize")?.body.text).toBe(nextQuestion.speak_text);
    await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "2");
    await finishUtterance(page);
    await expect(page.getByText("You said: I am a tailor.")).toBeVisible();
    const [, second] = calls.filter(({ path }) => path === "/onboarding/voice");
    expect(second?.headers["if-match"]).toBe('"3"');
    expect(second?.body).toMatch(/name="step"\r\n\r\noccupation\r\n/);
    expect(calls.some(({ path }) => path === "/voice/transcribe" || path === "/onboarding/respond")).toBe(false);
  });

  test("keeps listening through short pauses and auto-stops after sustained silence", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn(),
      prefs: { quiet_mode: true },
      handlers: { "POST /onboarding/voice": (_, route) => ok(route, nextQuestion, { ETag: '"3"' }) },
    });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await expect(button(page, "Stop")).toBeVisible();
    await page.clock.runFor(150);
    await page.evaluate(() => { document.documentElement.dataset.micRms = "0"; });
    await page.clock.runFor(600);
    expect(calls.filter(({ path }) => path === "/onboarding/voice")).toHaveLength(0);
    await expect(page.getByText("Listening…", { exact: true })).toBeVisible();
    await page.clock.runFor(700);
    await expect(page.getByText("You said: Fictional Worker")).toBeVisible();
    expect(calls.filter(({ path }) => path === "/onboarding/voice")).toHaveLength(1);
  });

  test("keeps Listening and Stop inside a short viewport during review", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 480 });
    await mock(page, {
      state: {
        ...review,
        summary: Object.fromEntries(Array.from({ length: 11 }, (_, index) =>
          [`Field ${index + 1}`, "Fictional answer"])),
      },
      prefs: { quiet_mode: true },
    });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    // The fixed canvas is scaled, so subpixel rounding can put full coverage just below 1.
    await expect(button(page, "Stop")).toBeInViewport({ ratio: 0.99 });
    await expect(page.getByText("Listening…", { exact: true })).toBeInViewport({ ratio: 0.99 });
    await expect(button(page, "Close")).toBeInViewport({ ratio: 0.99 });
  });

  test("limits continuous speech to twelve seconds", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn(),
      prefs: { quiet_mode: true },
      handlers: { "POST /onboarding/voice": (_, route) => ok(route, nextQuestion, { ETag: '"3"' }) },
    });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await expect(button(page, "Stop")).toBeVisible();
    await page.clock.runFor(100);
    await page.clock.fastForward(12_000);
    await expect(page.getByText("You said: Fictional Worker")).toBeVisible();
    expect(calls.filter(({ path }) => path === "/onboarding/voice")).toHaveLength(1);
  });

  test("explains silence in Urdu and ends after two six-second misses", async ({ page }) => {
    const message = "آواز سنائی نہیں دی۔ دوبارہ کوشش کریں یا جواب لکھیں۔";
    const { calls } = await mock(page, {
      state: turn({
        question: "آپ کا نام کیا ہے؟",
        localisation: { language: "ur", direction: "rtl", font_hint: "naskh" },
      }),
      handlers: voiceSessionHandlers,
    });
    await stubMicrophone(page, { rms: 0 });
    await stubSpeechAudio(page);
    await open(page, "onboarding");
    await button(page, "بات کریں").click();
    await finishSpeech(page, 1);
    await expect(page.getByText("سن رہا ہوں…")).toBeVisible();
    await page.clock.fastForward(6_100);
    await expect(page.getByText(message)).toBeVisible();
    await finishSpeech(page, 2);
    await expect(page.getByText("سن رہا ہوں…")).toBeVisible();
    await page.clock.fastForward(6_100);
    await finishSpeech(page, 3);
    await expect(button(page, "بات کریں")).toBeVisible();
    await expect(page.getByText("بول رہا ہوں…")).toHaveCount(0);
    await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "2");
    await expect(page.locator("html")).toHaveAttribute("data-mic-released", "2");
    expect(calls.filter(({ path }) => path === "/voice/synthesize").map(({ body }) => body.text)).toEqual([message, message]);
    expect(calls.some(({ path }) => path === "/onboarding/voice" || path === "/voice/transcribe")).toBe(false);
  });

  test("barge-in stops playback and closing the sheet releases the second mic", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn(),
      handlers: {
        ...voiceSessionHandlers,
        "POST /onboarding/voice": (_, route) => ok(route, nextQuestion, { ETag: '"3"' }),
      },
    });
    await stubMicrophone(page);
    await stubSpeechAudio(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await finishSpeech(page, 1);
    await finishUtterance(page);
    await expect(page.locator("html")).toHaveAttribute("data-audio-plays", "2");
    await button(page, "Talk").click();
    await expect(button(page, "Stop")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-audio-paused", "true");
    await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "2");
    await button(page, "Close").click();
    await expect(page.locator("html")).toHaveAttribute("data-mic-released", "2");
    expect(calls.filter(({ path }) => path === "/onboarding/voice")).toHaveLength(1);
  });

  for (const setting of ["quiet mode", "autoplay off"]) {
    test(`shows the answer and reopens the mic without playback with ${setting}`, async ({ page }) => {
      const { calls } = await mock(page, {
        state: turn(),
        prefs: { quiet_mode: setting === "quiet mode" },
        handlers: {
          ...voiceSessionHandlers,
          "GET /voice/preferences": (_, route) => ok(route, {
            preferences: { quiet_mode: setting === "quiet mode" }, autoplay: setting !== "autoplay off",
          }),
          "POST /onboarding/voice": (_, route) => ok(route, nextQuestion, { ETag: '"3"' }),
        },
      });
      await stubMicrophone(page);
      await stubSpeechAudio(page);
      await open(page, "onboarding");
      await button(page, "Talk").click();
      await finishUtterance(page);
      await expect(page.getByText("I saved your name.")).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "2");
      await button(page, "Stop").click();
      await expect(page.locator("html")).toHaveAttribute("data-mic-released", "2");
      await expect(page.locator("html")).not.toHaveAttribute("data-audio-plays", /.+/);
      expect(calls.some(({ path }) => path === "/assistant/speech" || path === "/voice/synthesize")).toBe(false);
    });
  }

  for (const status of [404, 501, 503]) {
    test(`falls back to transcribe and respond on HTTP ${status}`, async ({ page }) => {
      const { calls } = await mock(page, {
        state: turn(),
        handlers: {
          ...voiceSessionHandlers,
          "POST /onboarding/voice": (_, route) => fail(route, status),
          "POST /voice/transcribe": (_, route) => ok(route, { status: "ok", text: "Fictional Worker" }),
          "POST /onboarding/respond": (_, route) => ok(route, { ...nextQuestion, heard: undefined }, { ETag: '"3"' }),
        },
      });
      await stubMicrophone(page);
      await stubSpeechAudio(page);
      await page.route("**/voice/bank/index.json", (route) => route.fulfill({ json: { version: 1, clips: {} } }));
      await open(page, "onboarding");
      await button(page, "Talk").click();
      await finishSpeech(page, 1);
      await finishUtterance(page);
      await expect(page.getByText("You said: Fictional Worker")).toBeVisible();
      expect(calls.find(({ path }) => path === "/voice/transcribe")?.body).toContain('name="audio"; filename="answer.webm"');
      expect(calls.find(({ path }) => path === "/onboarding/respond")).toMatchObject({
        body: { step: "name", text: "Fictional Worker" }, headers: { "if-match": '"2"' },
      });
      await finishSpeech(page, 2);
      expect(calls.find(({ path }) => path === "/voice/synthesize")?.body.text).toBe(nextQuestion.speak_text);
      await expect(button(page, "Stop")).toBeVisible();
    });
  }

  test("reads the summary and exact consent, then confirms using the voice turn revision", async ({ page }) => {
    const { calls } = await mock(page, {
      state: review,
      handlers: {
        ...voiceSessionHandlers,
        "POST /onboarding/voice": (_, route) =>
          ok(route, { ...review, heard: "Yes", review_decision: "approve" }, { ETag: 'W/"5"' }),
        "POST /onboarding/confirm": (_, route) => ok(route, completed, { ETag: '"6"' }),
      },
    });
    await stubMicrophone(page);
    await stubSpeechAudio(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await expect(page.getByText(/May I save your profile and employment details/)).toBeVisible();
    await expect(button(page, "Allow storing profile details")).toHaveCount(0);
    await finishSpeech(page, 1);
    expect(calls.find(({ path }) => path === "/voice/synthesize")?.body.text)
      .toBe("Name. Test Worker. Wage. 900 PKR. May I save your profile and employment details? Say yes to give permission, or tell me what to change.");
    expect(calls.some(({ path }) => path === "/onboarding/confirm")).toBe(false);
    await finishUtterance(page);
    await expect(page.getByText("Keeping track of your pay")).toBeVisible();
    expect(calls.find(({ path }) => path === "/onboarding/confirm")).toMatchObject({
      body: { approved: true, consents: { store_profile_details: true, store_employment_details: true } },
      headers: { "if-match": '"5"' },
    });
  });

  test("a spoken review correction follows the returned step without confirming", async ({ page }) => {
    const { calls } = await mock(page, {
      state: review,
      prefs: { quiet_mode: true },
      handlers: {
        "POST /onboarding/voice": (_, route) => ok(route, turn({
          heard: "Change my name", review_decision: "change",
        }), { ETag: '"5"' }),
      },
    });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await finishUtterance(page);
    await expect(page.getByText("What is your name?")).toBeVisible();
    await expect(page.getByText("You said: Change my name")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-mic-opened", "2");
    expect(calls.some(({ path }) => path === "/onboarding/confirm")).toBe(false);
  });

  test("reveals the old controls on demand and submits typed answers without opening the mic", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn({ optional: true }),
      handlers: { "POST /onboarding/respond": (_, route) => ok(route, nextQuestion, { ETag: '"3"' }) },
    });
    await open(page, "onboarding");
    await button(page, "Confirm & Continue").click();
    await expect(page.getByRole("textbox", { name: "Full Name" })).toHaveCount(0);
    await expect(button(page, "Skip question")).toHaveCount(0);
    await button(page, "Type or choose instead").click();
    await expect(button(page, "Skip question")).toBeVisible();
    await page.getByRole("textbox", { name: "Full Name" }).fill("Fictional Worker");
    await button(page, "Save answer").click();
    await expect(button(page, "Tailor")).toBeVisible();
    expect(calls.find(({ path }) => path === "/onboarding/respond")?.body)
      .toEqual({ step: "name", text: "Fictional Worker" });
    expect(calls.some(({ path }) => path === "/onboarding/voice")).toBe(false);
  });

  test("shows the manual controls immediately when recording is unsupported", async ({ page }) => {
    await mock(page, { state: turn() });
    await page.addInitScript(() => Object.defineProperty(window, "MediaRecorder", { value: undefined }));
    await open(page, "onboarding");
    await button(page, "Confirm & Continue").click();
    await expect(page.getByRole("textbox", { name: "Full Name" })).toBeEditable();
    await expect(button(page, "Talk")).toHaveCount(0);
  });

  test("does not send audio when microphone access is denied", async ({ page }) => {
    const { calls } = await mock(page, { state: turn(), prefs: { quiet_mode: true } });
    await stubMicrophone(page, { denied: true });
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await expect(page.getByText("Microphone permission was denied. You can type or choose an answer.")).toBeVisible();
    await button(page, "Type or choose instead").click();
    await expect(page.getByLabel("Full Name", { exact: true })).toBeEditable();
    expect(calls.some(({ path }) => path === "/onboarding/voice")).toBe(false);
  });

  test("backgrounding releases the microphone and waits for another tap", async ({ page }) => {
    const { calls } = await mock(page, { state: turn() });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await expect(button(page, "Stop")).toBeVisible();
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { value: true, configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(page.locator("html")).toHaveAttribute("data-mic-released", "1");
    await expect(button(page, "Talk")).toBeVisible();
    expect(calls.some(({ path }) => path === "/onboarding/voice")).toBe(false);
  });

  test("allows a fresh tap after a network failure", async ({ page }) => {
    let tries = 0;
    await mock(page, {
      state: turn(), prefs: { quiet_mode: true },
      handlers: {
        "POST /onboarding/voice": (_, route) => ++tries === 1
          ? route.abort("failed") : ok(route, nextQuestion, { ETag: '"3"' }),
      },
    });
    await stubMicrophone(page);
    await open(page, "onboarding");
    await button(page, "Talk").click();
    await finishUtterance(page);
    await expect(page.getByText("I couldn't get your answer. Please try again.")).toBeVisible();
    await button(page, "Talk").click();
    await finishUtterance(page);
    await expect(page.getByText("You said: Fictional Worker")).toBeVisible();
  });
});

test.describe("Spoken language selection", () => {
  test("carries a spoken language request across sign-in and into the next onboarding turn", async ({ page }) => {
    const { calls } = await mock(page, {
      signedIn: false,
      state: languageTurn,
      handlers: {
        ...voiceSessionHandlers,
        "POST /onboarding/voice": (_, route) => ok(route, turn({
          question: "تہاڈا ناں کی اے؟",
          speak_text: "تہاڈا ناں کی اے؟",
          heard: "پنجابی",
          localisation: { language: "pa", direction: "rtl", font_hint: "naskh" },
        }), { ETag: '"4"' }),
      },
    });
    await stubMicrophone(page);
    await stubSpeechAudio(page);
    await open(page);
    await button(page, "Speak or Select Language").click();
    expect(calls).toHaveLength(0);
    await signIn(page);
    await button(page, "Talk").click();
    await finishSpeech(page, 1);
    await finishUtterance(page);
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(page.getByText("تہاڈا ناں کی اے؟")).toBeVisible();
    await expect(page.getByText("تسی آکھیا: پنجابی")).toBeVisible();
    await finishSpeech(page, 2);
    await expect(page.getByText("سن رہیا آں…")).toBeVisible();
    expect(calls.find(({ path }) => path === "/onboarding/voice")?.headers["if-match"]).toBe('"3"');
  });

  test("a returning account hears the saved language and can correct it by typing", async ({ page }) => {
    let language = "en";
    const { calls } = await mock(page, {
      signedIn: false,
      handlers: {
        ...voiceSessionHandlers,
        "GET /preferences": (_, route) => ok(route, { preferences: { ...preferences, language } }),
        "POST /voice/transcribe": (_, route) => ok(route, { status: "ok", text: "Punjabi" }),
        "POST /sessions": (_, route) => ok(route, { session_id: "a2345678b2345678d2345678c2345678" }),
        "POST /assistant/message": ({ body }, route) => {
          language = body.action_payload.language === "Punjabi" ? "pa" : "en";
          return ok(route, { status: "success", ui_preferences: { language } });
        },
      },
    });
    await stubMicrophone(page);
    await stubSpeechAudio(page);
    await open(page);
    await button(page, "Speak or Select Language").click();
    await signIn(page);
    await expect(button(page, "پنجابی")).toHaveCount(0);
    await button(page, "Talk").click();
    await finishUtterance(page);
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(page.getByText("تسی آکھیا: Punjabi")).toBeVisible();
    await finishSpeech(page, 1);
    await expect(button(page, "ہو گیا")).toBeVisible();
    expect(calls.find(({ path }) => path === "/assistant/message")?.body).toMatchObject({
      action: "LANGUAGE_SELECTION",
      action_payload: { language: "Punjabi", script: "native" },
    });
    await button(page, "لکھ کے یا چن کے جواب دیو").click();
    await page.getByLabel("اپنی بولی دا ناں لکھو", { exact: true }).fill("English");
    await page.getByLabel("اپنی بولی دا ناں لکھو", { exact: true }).press("Enter");
    await expect(page.locator("html")).toHaveAttribute("lang", "en-PK");
    expect(calls.filter(({ path }) => path === "/assistant/message").map(({ body }) => body.action_payload.language))
      .toEqual(["Punjabi", "English"]);
  });
});

test.describe("Dashboard", () => {
  test("lets payroll, notifications and case empty states render independently of the greeting", async ({
    page,
  }) => {
    await mock(page, {
      handlers: { "POST /assistant/greeting": (_, route) => fail(route) },
    });
    await open(page, "home");
    await expect(page.getByText("Greeting unavailable.")).toBeVisible();
    await expect(page.getByText("No wage records this month.")).toBeVisible();
    await expect(page.getByText("No wage recorded yet.")).toBeVisible();
    await expect(page.getByText("No active alerts.")).toBeVisible();
    await expect(page.getByText("No case updates.")).toBeVisible();
  });

  test("formats only real ledger amounts and requests Pakistan work dates", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      handlers: {
        "GET /wages/analysis": (_, route) => ok(route, analyzedWages),
      },
    });
    await open(page, "home");
    await expect(page.getByText(/You’re owed Rs 178\.75/)).toBeVisible();
    await expect(page.getByText(/721\.25/).first()).toBeVisible();
    const dateQueries = calls
      .filter(({ path }) => path === "/wages/analysis")
      .map(({ query }) => ({
        start: query.get("start"),
        end: query.get("end"),
        granularity: query.get("granularity"),
      }));
    expect(dateQueries).toEqual(
      expect.arrayContaining([
        { start: today.slice(0, 7) + "-01", end: today, granularity: "day" },
        { start: today, end: today, granularity: "day" },
      ]),
    );
  });

  test("does not replace missing expected pay or outstanding balances with zero", async ({
    page,
  }) => {
    await mock(page, {
      handlers: {
        "GET /wages/analysis": (_, route) =>
          ok(route, {
            ...analyzedWages,
            status: "incomplete",
            totals: {
              ...analyzedWages.totals,
              outstanding_pkr: null,
              expected_pkr: null,
            },
          }),
      },
    });
    await open(page, "home");
    // The restored home card shows an explicit placeholder, never Rs 0, for unknown balances.
    await expect(page.getByText("You’re owed —", { exact: true })).toBeVisible();
    await expect(page.getByText("/ — PKR", { exact: true })).toBeVisible();
    await expect(
      page.getByText("Some totals need more work or pay details."),
    ).toBeVisible();
    await expect(page.getByText(/721\.25/).first()).toBeVisible();
  });

  test("recovers a monthly ledger failure with an explicit retry", async ({
    page,
  }) => {
    let calls = 0;
    await mock(page, {
      handlers: {
        "GET /wages/analysis": (call, route) => {
          if (call.query.get("start") === today && today.slice(-2) !== "01")
            return ok(route, emptyWages);
          return ++calls === 1 ? fail(route) : ok(route, analyzedWages);
        },
      },
    });
    await open(page, "home");
    await button(page, "Retry monthly wages").click();
    await expect(page.getByText(/You’re owed Rs 178\.75/)).toBeVisible();
  });

  test("a second job selects that job’s backend ledger", async ({ page }) => {
    const { calls } = await mock(page, {
      handlers: {
        "GET /employment": (_, route) =>
          ok(route, [
            job,
            {
              ...job,
              employment_id: "job-678901",
              is_primary: false,
              occupation: "Baker",
            },
          ]),
      },
    });
    await open(page, "home");
    await button(page, "Baker").click();
    await expect
      .poll(
        () =>
          calls.filter(
            ({ query }) => query.get("employment_id") === "job-678901",
          ).length,
      )
      .toBe(2);
  });

  test("keeps the greeting text and suppresses audio in quiet mode", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      prefs: { quiet_mode: true },
      handlers: {
        "POST /assistant/greeting": (_, route) =>
          ok(route, { ...messages, reason: "quiet_mode", speak: false }),
      },
    });
    await open(page, "home");
    await expect(page.getByText(messages.text)).toBeVisible();
    await expect(button(page, "Tap to hear your summary")).toHaveCount(0);
    expect(calls.some(({ path }) => path === "/assistant/speech")).toBe(false);
  });

  test("loads greeting speech only after a user gesture and keeps text if audio fails", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      handlers: {
        "POST /assistant/greeting": (_, route) =>
          ok(route, { ...messages, speak: true, requires_user_gesture: true }),
        "POST /assistant/speech": (_, route) => fail(route),
      },
    });
    await open(page, "home");
    const listen = button(page, "Tap to hear your summary");
    await expect(listen).toBeVisible();
    expect(calls.some(({ path }) => path === "/assistant/speech")).toBe(false);
    await listen.click();
    await expect(
      page.getByText("Audio is unavailable. The text is still available."),
    ).toBeVisible();
    await expect(page.getByText(messages.text)).toBeVisible();
    expect(
      calls.find(({ path }) => path === "/assistant/speech")?.body,
    ).toEqual({ source: "greeting", allow_experimental: true });
  });

  test("uses returned recent payments and case status, including the true external status", async ({
    page,
  }) => {
    await mock(page, {
      handlers: {
        "GET /diary/records": (_, route) => ok(route, [diary]),
        "GET /cases": (_, route) => ok(route, [caseUpdate]),
      },
    });
    await open(page, "home");
    await expect(
      page.getByRole("button", { name: /Payment · .*721.25/ }),
    ).toBeVisible();
    await expect(button(page, "Unpaid wages")).toBeVisible();
    await expect(
      page.getByText("Not submitted", { exact: true }),
    ).toBeVisible();
  });

  test("requires an explicit wage review and preserves the idempotency key through ambiguous failure", async ({
    page,
  }) => {
    let writes = 0;
    const { calls } = await mock(page, {
      handlers: {
        "POST /diary/records": (_, route) =>
          ++writes === 1 ? route.abort("failed") : ok(route, diary),
      },
    });
    await open(page, "home");
    await button(page, "Record wage").click();
    await page
      .getByLabel("Amount received (PKR)", { exact: true })
      .fill("721.25");
    await button(page, "Review payment").click();
    expect(writes).toBe(0);
    await button(page, "Confirm payment").click();
    await expect(
      page.getByText("Service unavailable.", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText("Payment recorded.")).toHaveCount(0);
    await button(page, "Confirm payment").click();
    await expect(page.getByText("Payment recorded.")).toBeVisible();
    const receipts = calls.filter(
      ({ path, method }) => path === "/diary/records" && method === "POST",
    );
    expect(receipts).toHaveLength(2);
    expect(receipts[0]?.headers["idempotency-key"]).toBeTruthy();
    expect(receipts[1]?.headers["idempotency-key"]).toBe(
      receipts[0]?.headers["idempotency-key"],
    );
    expect(receipts[0]?.body).toMatchObject({
      kind: "payment",
      amount_pkr: "721.25",
      payment_date: today,
    });
  });

  test("requires wage consent before review and grants it before saving", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      wageConsent: false,
      handlers: {
        "PATCH /profile/consents": (_, route) =>
          ok(route, { consents: { store_wage_records: true } }),
        "POST /diary/records": (_, route) => ok(route, diary),
      },
    });
    await open(page, "home");
    await button(page, "Record wage").click();
    await page
      .getByLabel("Amount received (PKR)", { exact: true })
      .fill("721.25");
    await expect(button(page, "Review payment")).toBeDisabled();
    await button(page, "Allow storing wage records").click();
    await button(page, "Review payment").click();
    await button(page, "Confirm payment").click();
    await expect(page.getByText("Payment recorded.")).toBeVisible();
    const writes = calls.filter(
      ({ method, path }) =>
        method === "PATCH" || (method === "POST" && path === "/diary/records"),
    );
    expect(writes.map(({ path }) => path)).toEqual([
      "/profile/consents",
      "/diary/records",
    ]);
  });

  test("approves an actual pending change with its own session and an idempotency key", async ({
    page,
  }) => {
    let pending = true;
    const { calls } = await mock(page, {
      handlers: {
        "POST /assistant/greeting": (_, route) =>
          ok(route, {
            ...messages,
            recommendations: [
              { action: "review_pending", label: "Review pending changes" },
            ],
          }),
        "GET /assistant/memory": (_, route) =>
          ok(route, {
            pending_actions: pending
              ? [
                  {
                    confirmation_id: "confirmation-test",
                    session_id: "session-test",
                    expires_at: "2099-01-01T00:00:00Z",
                    change: {
                      kind: "wage_record_create",
                      summary_for_user: "Record the reviewed payment.",
                    },
                  },
                ]
              : [],
          }),
        "POST /agent/confirm": (_, route) => {
          pending = false;
          return ok(route, {
            status: "success",
            message: "Confirmed by server.",
          });
        },
      },
    });
    await open(page, "home");
    await button(page, "Review pending changes").click();
    await expect(page.getByText("Record the reviewed payment.")).toBeVisible();
    expect(calls.some(({ path }) => path === "/agent/confirm")).toBe(false);
    await button(page, "Approve change").click();
    await expect(page.getByText("Confirmed by server.")).toBeVisible();
    await expect(page.getByText("No pending changes.")).toBeVisible();
    const confirm = calls.find(({ path }) => path === "/agent/confirm");
    expect(confirm?.headers["idempotency-key"]).toBeTruthy();
    expect(confirm?.body).toEqual({
      session_id: "session-test",
      confirmation_id: "confirmation-test",
      approved: true,
    });
  });

  test("saves a language preference before switching the home UI", async ({
    page,
  }) => {
    const { calls } = await mock(page);
    await open(page, "home");
    await button(page, "Change language").click();
    await button(page, "Type or choose instead").click();
    await button(page, "پنجابی").click();
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(button(page, "مزدوری لکھو")).toBeVisible();
    expect(calls.find(({ method }) => method === "PATCH")?.body).toEqual({
      language: "pa",
      script: "native",
    });
  });

  test("a signed-in language link refreshes the briefing and alerts in the chosen language", async ({ page }) => {
    let language: "en" | "pa" = "en";
    const { calls } = await mock(page, {
      handlers: {
        "GET /preferences": (_, route) => ok(route, { preferences: { ...preferences, language } }),
        "PATCH /preferences": ({ body }, route) => {
          language = body.language;
          return ok(route, { preferences: { ...preferences, language } });
        },
        "POST /assistant/greeting": (_, route) => ok(route, {
          ...messages,
          localisation: { language },
          text: language === "en" ? "English test briefing." : "پنجابی خلاصہ۔",
        }),
        "GET /alerts": (_, route) => ok(route, [{
          ...alert, title: language === "en" ? "English test alert" : "پنجابی خبرداری",
        }]),
      },
    });
    await page.goto("/?screen=home");
    await expect(page.getByText("English test briefing.", { exact: true })).toBeVisible();
    await expect(page.getByText("English test alert", { exact: true })).toBeVisible();
    await page.evaluate(() => {
      history.pushState(null, "", "/?screen=home&lang=pa");
      dispatchEvent(new PopStateEvent("popstate"));
    });
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.getByText("English test briefing.", { exact: true })).toHaveCount(0);
    await expect(page.getByText("English test alert", { exact: true })).toHaveCount(0);
    await expect(page.getByText("پنجابی خلاصہ۔", { exact: true })).toBeVisible();
    await expect(page.getByText("پنجابی خبرداری", { exact: true })).toBeVisible();
    expect(calls.filter(({ method, path }) => method === "PATCH" && path === "/preferences")
      .map(({ body }) => body)).toEqual([{ language: "pa", script: "native" }]);
    await page.reload();
    await expect(page.getByText("پنجابی خلاصہ۔", { exact: true })).toBeVisible();
    expect(calls.filter(({ method, path }) => method === "PATCH" && path === "/preferences")).toHaveLength(1);
  });

  test("a signed-in onboarding language link changes the question without restarting the draft", async ({ page }) => {
    const { calls } = await mock(page, {
      state: turn({
        question: "آپ کا نام کیا ہے؟",
        speak_text: "آپ کا نام کیا ہے؟",
        localisation: { language: "ur", direction: "rtl", font_hint: "naskh" },
      }),
      handlers: {
        "GET /voice/preferences": (_, route) => ok(route, { preferences, autoplay: false }),
        "POST /onboarding/respond": (_, route) => ok(route, turn({
          question: "تہاڈا ناں کی اے؟",
          speak_text: "تہاڈا ناں کی اے؟",
          localisation: { language: "pa", direction: "rtl", font_hint: "naskh" },
        }), { ETag: '"3"' }),
      },
    });
    await page.goto("/?screen=onboarding&lang=pa");
    await expect(page.locator("html")).toHaveAttribute("lang", "pa-Arab-PK");
    await button(page, "تصدیق کرو تے اگے ودھو").click();
    await expect(page.getByText("تہاڈا ناں کی اے؟", { exact: true })).toBeVisible();
    await expect(page.getByText("آپ کا نام کیا ہے؟", { exact: true })).toHaveCount(0);
    expect(calls.find(({ path }) => path === "/onboarding/respond")).toMatchObject({
      body: { step: "language", value: "pa" },
      headers: { "if-match": '"2"' },
    });
    expect(calls.some(({ path }) => path === "/onboarding/start")).toBe(false);
  });

  test("leaves the current language intact if the server rejects the update", async ({
    page,
  }) => {
    await mock(page, {
      handlers: { "PATCH /preferences": (_, route) => fail(route) },
    });
    await open(page, "home");
    await button(page, "Change language").click();
    await button(page, "Type or choose instead").click();
    await button(page, "پنجابی").click();
    await expect(
      page.getByText("The change could not be verified. Try the action again."),
    ).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  });
});

test.describe("Notifications and alerts", () => {
  test("deduplicates copies of the same notification delivery", async ({
    page,
  }) => {
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) =>
          ok(route, [notification, notification, reminderNotice]),
      },
    });
    await open(page, "notifications");
    await expect(button(page, "Payment alert")).toHaveCount(1);
    await expect(button(page, "Case follow-up")).toBeVisible();
  });

  test("marks the notification read without mutating the alert", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      handlers: {
        "GET /notifications": (_, route) => ok(route, [notification]),
        "POST /notifications/notice-123456/read": (_, route) =>
          ok(route, { ...notification, read: true }),
      },
    });
    await open(page, "notifications");
    await button(page, "Payment alert").click();
    await button(page, "Mark notification as read").click();
    await expect(page.getByText("Read", { exact: true })).toBeVisible();
    expect(
      calls.some(
        ({ path, method }) => method === "POST" && path.startsWith("/alerts/"),
      ),
    ).toBe(false);
  });

  test("respects the unread-only filter", async ({ page }) => {
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) =>
          ok(route, [notification, { ...reminderNotice, read: true }]),
      },
    });
    await open(page, "notifications");
    await expect(button(page, "Case follow-up")).toBeVisible();
    await button(page, "Unread only").click();
    await expect(button(page, "Case follow-up")).toHaveCount(0);
    await expect(button(page, "Payment alert")).toBeVisible();
  });

  test("opens the related alert by its source ID and supports the diary action", async ({
    page,
  }) => {
    const { calls } = await mock(page, {
      handlers: {
        "GET /notifications": (_, route) => ok(route, [notification]),
        "GET /alerts/alert-123456": (_, route) => ok(route, alert),
      },
    });
    await open(page, "notifications");
    await button(page, "Payment alert").click();
    await button(page, "Open alert").click();
    await expect(page.getByText(alert.message)).toBeVisible();
    await button(page, "Review in diary").click();
    await expect(
      page.getByText("HaqDiary", { exact: true }).first(),
    ).toBeVisible();
    expect(calls.some(({ path }) => path === "/alerts/alert-123456")).toBe(
      true,
    );
  });

  test("opens a case reminder on the cases screen", async ({ page }) => {
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) => ok(route, [reminderNotice]),
      },
    });
    await open(page, "notifications");
    await button(page, "Case follow-up").click();
    await button(page, "Open related screen").click();
    await expect(
      page.getByText("My Cases", { exact: true }).first(),
    ).toBeVisible();
  });

  test("requests active and read alerts as repeated status parameters", async ({
    page,
  }) => {
    const { calls } = await mock(page);
    await open(page, "notifications");
    await button(page, "Alerts").click();
    await expect(page.getByText("No active or read alerts.")).toBeVisible();
    const query = calls.find(({ path }) => path === "/alerts")?.query;
    expect(query?.getAll("status")).toEqual(["active", "read"]);
    expect(query?.get("limit")).toBe("100");
  });

  test("marks an alert read, then dismisses it and refreshes the list", async ({
    page,
  }) => {
    let status = "active";
    const { calls } = await mock(page, {
      handlers: {
        "GET /alerts": (_, route) =>
          ok(route, status === "dismissed" ? [] : [{ ...alert, status }]),
        "GET /alerts/alert-123456": (_, route) =>
          ok(route, { ...alert, status }),
        "POST /alerts/alert-123456/read": (_, route) => {
          status = "read";
          return ok(route, { ...alert, status });
        },
        "POST /alerts/alert-123456/dismiss": (_, route) => {
          status = "dismissed";
          return ok(route, { ...alert, status });
        },
      },
    });
    await open(page, "notifications");
    await button(page, "Alerts").click();
    await button(page, "Wage needs review").click();
    await button(page, "Mark alert as read").click();
    await expect(page.getByText("Read", { exact: true })).toBeVisible();
    await button(page, "Dismiss alert").click();
    await expect(page.getByText("No active or read alerts.")).toBeVisible();
    expect(
      calls.filter(({ method }) => method === "POST").map(({ path }) => path),
    ).toEqual(
      expect.arrayContaining([
        "/alerts/alert-123456/read",
        "/alerts/alert-123456/dismiss",
      ]),
    );
  });

  test("retains an unread notification when its update fails", async ({
    page,
  }) => {
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) => ok(route, [notification]),
        "POST /notifications/notice-123456/read": (_, route) => fail(route),
      },
    });
    await open(page, "notifications");
    await button(page, "Payment alert").click();
    await button(page, "Mark notification as read").click();
    await expect(
      page.getByText("The change could not be verified. Try the action again."),
    ).toBeVisible();
    await expect(button(page, "Mark notification as read")).toBeEnabled();
    await expect(page.getByText("Read", { exact: true })).toHaveCount(0);
  });

  test("reloads unavailable notifications on retry", async ({ page }) => {
    let reads = 0;
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) =>
          ++reads === 1 ? fail(route) : ok(route, [notification]),
      },
    });
    await open(page, "notifications");
    await button(page, "Retry").click();
    await expect(button(page, "Payment alert")).toBeVisible();
  });

  test("leaves a notification detail open if its linked alert cannot be read until retry", async ({
    page,
  }) => {
    let reads = 0;
    await mock(page, {
      handlers: {
        "GET /notifications": (_, route) => ok(route, [notification]),
        "GET /alerts/alert-123456": (_, route) =>
          ++reads === 1 ? fail(route) : ok(route, alert),
      },
    });
    await open(page, "notifications");
    await button(page, "Payment alert").click();
    await button(page, "Open alert").click();
    await button(page, "Retry").click();
    await expect(page.getByText(alert.message)).toBeVisible();
  });

  test("persists quiet mode in preferences", async ({ page }) => {
    const { calls } = await mock(page);
    await open(page, "notifications");
    await button(page, "Preferences").click();
    await button(page, "Quiet mode").click();
    await expect(button(page, "Quiet mode")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(calls.find(({ method }) => method === "PATCH")?.body).toEqual({
      quiet_mode: true,
    });
    await page.reload();
    await button(page, "Preferences").click();
    await expect(button(page, "Quiet mode")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  test("saves the state of a scheduled reminder", async ({ page }) => {
    let enabled = true;
    const { calls } = await mock(page, {
      handlers: {
        "GET /reminders": (_, route) =>
          ok(route, [
            { reminder_id: "reminder-1234", kind: "salary_upcoming", enabled },
          ]),
        "PATCH /reminders/reminder-1234": (call, route) => {
          enabled = call.body.enabled;
          return ok(route, { enabled });
        },
      },
    });
    await open(page, "notifications");
    await button(page, "Preferences").click();
    const reminder = button(page, "Upcoming payday");
    await expect(reminder).toHaveAttribute("aria-pressed", "true");
    await reminder.click();
    await expect(reminder).toHaveAttribute("aria-pressed", "false");
    expect(calls.find(({ method }) => method === "PATCH")?.body).toEqual({
      enabled: false,
    });
  });
});

test.describe("Agent Observatory", () => {
  test("a worker deep link shows access denied without touching developer APIs", async ({
    page,
  }) => {
    const { calls } = await mock(page);
    await open(page, "observatory");
    await expect(page.getByText("Access denied.")).toBeVisible();
    expect(calls.some(({ path }) => path.startsWith("/dev/"))).toBe(false);
  });

  test("the backend can deny a claimed judge and no metrics are shown", async ({
    page,
  }) => {
    await mock(page, {
      claims: { judge: true },
      handlers: {
        "GET /dev/traces/recent": (_, route) => fail(route, 403, "FORBIDDEN"),
      },
    });
    await open(page, "observatory");
    await expect(page.getByText("Access denied.")).toBeVisible();
    await expect(page.getByText("Execution metrics")).toHaveCount(0);
  });

  test("a developer sees true empty states and both API calls", async ({
    page,
  }) => {
    const { calls } = await mock(page, { claims: { developer: true } });
    await open(page, "observatory");
    await expect(page.getByText("No recent metrics.")).toBeVisible();
    await expect(page.getByText("No recent executions.")).toBeVisible();
    expect(
      calls
        .find(({ path }) => path === "/dev/traces/recent")
        ?.query.get("limit"),
    ).toBe("25");
  });

  test("shows returned model, tool and error metrics without exposing extra trace fields", async ({
    page,
  }) => {
    await mock(page, {
      claims: { developer: true },
      handlers: {
        "GET /dev/observability/summary": (_, route) =>
          ok(route, [
            {
              intent: "WAGE_ANALYSIS",
              agent: "PersonalAssistantAgent",
              count: 3,
              p50_ms: 20,
              p95_ms: 45,
              model_calls: 2,
              tool_calls: 1,
              statuses: { success: 2, failed: 1 },
              tokens: { input: 55 },
              est_cost_usd: null,
              errors: { TIMEOUT: 1 },
            },
          ]),
        "GET /dev/traces/recent": (_, route) =>
          ok(route, [
            {
              request_id: "request-123",
              agents: ["PersonalAssistantAgent"],
              intents: ["WAGE_ANALYSIS"],
              status: "failed",
              duration_ms: 45,
              models_used: ["example-model"],
              tools_used: ["wage_summary"],
              tool_statuses: { wage_summary: "ok" },
              errors: ["TIMEOUT"],
              unsupported_test_field: "rendering this field would be a defect",
            },
          ]),
      },
    });
    await open(page, "observatory");
    await expect(page.getByText("20 / 45 ms")).toBeVisible();
    await expect(page.getByText("example-model")).toBeVisible();
    await expect(page.getByText("Wage summary · Successful")).toBeVisible();
    await expect(page.getByText("Timed out", { exact: true })).toBeVisible();
    await expect(
      page.getByText("rendering this field would be a defect"),
    ).toHaveCount(0);
  });
});

// Opt in only for a real proxy smoke. Firebase receives a unique fictional account.
// Its application data and sign-in are verified deleted in the finally block.
test("live shell smoke through proxy @live", async ({
  playwright,
  baseURL,
}) => {
  test.skip(
    process.env.HAQMERA_SHELL_LIVE !== "1",
    "Live smoke requires explicit opt-in.",
  );
  test.setTimeout(75000);
  const firebaseKey = /^EXPO_PUBLIC_FIREBASE_API_KEY=(.*)$/m
    .exec(readFileSync(".env.local", "utf8"))?.[1]
    ?.trim();
  expect(!!firebaseKey, "public Firebase configuration").toBe(true);
  const account = await playwright.request.newContext({ timeout: 6000 });
  let token: string | undefined;
  try {
    const created = await account.post(
      `https://identitytoolkit.googleapis.com/v1/accounts:signUp?key=${firebaseKey}`,
      {
        data: {
          email: `smoke-${randomUUID()}@example.com`,
          password: randomUUID(),
          returnSecureToken: true,
        },
      },
    );
    if (!created.ok())
      throw new Error(`Firebase signup HTTP ${created.status()}`);
    token = (await created.json()).idToken as string;
    const headers = { Authorization: `Bearer ${token}` };
    const status = await account.get(`${baseURL}/api/v1/onboarding/status`, {
      headers,
    });
    expect(status.status()).toBe(200);
    expect(!!status.headers().etag).toBe(true);
    expect((await status.json()).data.status).toBe("not_started");
    const draft = await account.post(`${baseURL}/api/v1/onboarding/start`, {
      headers: { ...headers, "Idempotency-Key": randomUUID() },
      data: { language: "en" },
    });
    expect(draft.status()).toBe(200);
    const revision = draft.headers().etag!;
    const saved = await account.post(`${baseURL}/api/v1/onboarding/respond`, {
      headers: { ...headers, "If-Match": revision },
      data: { step: "name", value: "Smoke Worker" },
    });
    expect(saved.status()).toBe(200);
    expect((await saved.json()).data.step).toBe("occupation");
    const preferences = await account.get(`${baseURL}/api/v1/preferences`, {
      headers,
    });
    expect(preferences.status()).toBe(200);
    const alerts = await account.get(
      `${baseURL}/api/v1/alerts?status=active&status=read&limit=100`,
      { headers },
    );
    expect(alerts.status()).toBe(200);
    expect(Array.isArray((await alerts.json()).data)).toBe(true);
    const denied = await account.get(
      `${baseURL}/api/v1/dev/observability/summary`,
      { headers },
    );
    expect(denied.status()).toBe(403);
  } finally {
    try {
      if (token) {
        let cleaned = false;
        for (let attempt = 0; attempt < 3 && !cleaned; attempt++) {
          const response = await account
            .delete(`${baseURL}/api/v1/account`, {
              headers: { Authorization: `Bearer ${token}` },
              data: { confirmation: "DELETE MY ACCOUNT" },
              timeout: 9000,
            })
            .catch(() => null);
          if (!response?.ok()) continue;
          const result = await response.json();
          cleaned =
            result.ok &&
            Array.isArray(result.data?.deleted_collections) &&
            result.data?.auth_account_deleted === true;
        }
        expect(
          cleaned,
          "application data and Firebase sign-in were deleted",
        ).toBe(true);
      }
    } finally {
      await account.dispose();
    }
  }
});
