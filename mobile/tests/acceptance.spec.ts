import { test, expect, type Page, type Response } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { translate, type Locale } from "../locale";
import { voiceCopy } from "../voice/copy";

const consent = [
  "Allow storing profile details", "Allow storing employment details", "Allow storing wage records",
];
const receiptTitle = "Synthetic wage receipt";
const reference = "SMOKE-TEST-ONLY";
const amount = "1234";
const agreed = "1500";
const label = (name: string, locale: Locale) => translate(name, locale);
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const input = (page: Page, name: string) => page.getByRole("textbox", { name, exact: true });
const exact = (page: Page, text: string) => page.getByText(text, { exact: true });

function responseFor(page: Page, path: RegExp, method = "POST") {
  const response = page.waitForResponse(response => response.request().method() === method &&
    path.test(new URL(response.url()).pathname), { timeout: 50_000 });
  // A failed click can leave its response waiter pending while independent steps run.
  void response.catch(() => {});
  return response;
}

async function envelope(response: Response) {
  const result = await response.json().catch(() => undefined);
  const path = new URL(response.url()).pathname.replace(/\b[a-f0-9]{24,}\b/g, "{id}");
  expect(response.ok() && result?.ok === true,
    `${response.request().method()} ${path}: HTTP ${response.status()} ${result?.error?.code ?? ""}`).toBe(true);
  return result.data;
}

async function send(page: Page, locale: Locale, message: string) {
  const box = input(page, voiceCopy(locale, "input"));
  if (!(await box.isVisible())) await button(page, voiceCopy(locale, "text")).click();
  await box.fill(message);
  const response = responseFor(page, /\/api\/v1\/assistant\/message$/);
  await button(page, voiceCopy(locale, "send")).click();
  return envelope(await response);
}

async function receipt(page: Page, date: string) {
  const png = await page.evaluate(({ date, amount, agreed }) => {
    const canvas = document.createElement("canvas");
    canvas.width = 560;
    canvas.height = 260;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#fff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "#000";
    context.font = "24px sans-serif";
    [
      "SYNTHETIC TEST RECEIPT",
      "Example Test Workshop",
      `Payment date: ${date}`,
      `Agreed wage: PKR ${agreed}`,
      `Cash received: PKR ${amount}`,
    ].forEach((line, index) => context.fillText(line, 24, 44 + index * 40));
    return canvas.toDataURL("image/png").split(",")[1]!;
  }, { date, amount, agreed });
  return { name: "synthetic-wage-receipt.png", mimeType: "image/png", buffer: Buffer.from(png, "base64") };
}

test("Phase 8 worker acceptance through the live proxy", async ({ page, request, baseURL }) => {
  test.skip(process.env.HAQMERA_ACCEPTANCE !== "1", "Opt in with HAQMERA_ACCEPTANCE=1 and npm run serve.");
  test.setTimeout(420_000);
  page.setDefaultTimeout(15_000);
  expect(baseURL && ["127.0.0.1", "localhost"].includes(new URL(baseURL).hostname), "Use a local same-origin proxy").toBeTruthy();
  const firebaseKey = /^EXPO_PUBLIC_FIREBASE_API_KEY=(\S+)$/m.exec(await readFile(".env.local", "utf8"))?.[1];
  expect(Boolean(firebaseKey), "Build the app with the Firebase key in mobile/.env.local").toBe(true);
  const email = `smoke-${randomUUID()}@example.com`;
  const password = `Aa1!${randomUUID()}`;
  const date = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Karachi" }).format(new Date());
  let registrationAttempted = false;
  let registrationStatus: number | undefined;
  if (process.env.HAQMERA_ACCEPTANCE_FIREBASE_RELAY === "1") {
    // In managed Chromium environments, Node can use the configured CA trust for Firebase.
    // Forward the real provider response, with TLS verification, through the test runner.
    for (const path of [
      /^https:\/\/identitytoolkit\.googleapis\.com\/v1\/accounts:/,
      /^https:\/\/securetoken\.googleapis\.com\/v1\/token\?/,
    ]) {
      await page.route(path, async route => {
        try {
          const response = await route.fetch({ timeout: 15_000, maxRedirects: 0 });
          await route.fulfill({ response });
        } catch {
          await route.abort("failed");
        }
      });
    }
  }
  const ur = (name: string) => label(name, "ur");
  const pick = (name: string) => button(page, ur(name)).click();
  const answer = async (name: string, value: string) => {
    await input(page, ur(name)).fill(value);
    await pick("Save answer");
  };
  const failures: string[] = [];
  const step = async (number: number, title: string, run: () => Promise<void>, ready = true) => {
    const description = `${number}. ${title}`;
    if (!ready) {
      console.info(`BLOCKED ${description}`);
      return false;
    }
    try {
      await test.step(description, run);
      console.info(`PASS ${description}`);
      return true;
    } catch (error) {
      failures.push(description);
      console.info(`FAIL ${description}`);
      const report = String(error).split("\n", 1)[0]!;
      console.info(report.replaceAll(email, "[test account]").replaceAll(password, "[password]"));
      return false;
    }
  };
  const click = (name: string) => button(page, name).click();
  let signedIn = false;
  let portalUrl: string | undefined;

  try {
    const welcome = await step(1, "Open Welcome", async () => {
      await page.goto("/");
      await expect(button(page, ur("Create account"))).toBeVisible();
    });
    const language = await step(2, "Select Urdu in Welcome", async () => {
      await pick("Urdu");
      await expect(page.locator("html")).toHaveAttribute("lang", "ur-PK");
    }, welcome);
    const registered = await step(3, "Register a new worker through the Urdu UI", async () => {
      await pick("Create account");
      await input(page, ur("Email address")).fill(email);
      await input(page, ur("Password")).fill(password);
      registrationAttempted = true;
      const signup = responseFor(page, /^\/v1\/accounts:signUp$/);
      await pick("Create account");
      const provider = await signup;
      registrationStatus = provider.status();
      expect(provider.ok(), `Firebase registration returned HTTP ${provider.status()}`).toBe(true);
      await button(page, ur("Confirm & Continue")).click({ timeout: 25_000 });
      await pick("Type or choose instead");
      await expect(input(page, ur("Full Name"))).toBeVisible({ timeout: 25_000 });
    }, language);
    const profile = await step(4, "Enter and confirm work details and consents in Urdu", async () => {
      await answer("Full Name", "آزمائشی کارکن");
      await click("فیکٹری ورکر");
      await click("پنجاب");
      await answer("District", "لاہور");
      await click("دیہاڑی");
      await answer("Start date (YYYY-MM-DD)", date.slice(0, 7) + "-01");
      await answer("Wage amount (PKR)", agreed);
      await answer("Working Hours", "8");
      await click("روزانہ");
      await pick("Skip question");
      await pick("Skip question");
      for (const name of consent) await pick(name);
      const result = responseFor(page, /\/api\/v1\/onboarding\/confirm$/);
      await pick("Confirm & Continue");
      expect((await envelope(await result)).status).toBe("completed");
    }, registered);
    const toured = await step(5, "Complete the Urdu tour", async () => {
      await expect(page.getByRole("heading", { name: ur("App tour") })).toBeVisible();
      const progress = page.getByText(/^\d+ \/ \d+$/, { exact: true });
      await expect(progress).toBeVisible();
      const [start, total] = (await progress.innerText()).split(" / ").map(Number);
      for (let i = start!; i <= total!; i++) {
        await expect(progress).toHaveText(`${i} / ${total}`);
        const [response] = await Promise.all([
          responseFor(page, /\/api\/v1\/assistant\/tour\/progress$/),
          pick(i === total ? "Finish tour" : "Next"),
        ]);
        const tour = await envelope(response);
        if (i === total) expect(tour.state).toBe("completed");
        else expect(tour.current_index).toBe(i);
      }
    }, profile);
    const dashboard = await step(6, "Read the Urdu dashboard and localized job", async () => {
      await expect(button(page, ur("Open profile"))).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("lang", "ur-PK");
      await expect(page.getByText(/فیکٹری ورکر/).first()).toBeVisible();
      await expect(exact(page, ur("Received this month"))).toBeVisible();
    }, toured);
    const proposed = await step(7, "Propose a wage from the Urdu assistant text box", async () => {
      await pick("Speak");
      const draft = await send(page, "ur",
        `${date} کو 8 گھنٹے کام کیا اور ${date} کو ${amount} روپے نقد ملے۔ میری اجرت درج کریں۔`);
      const missing = draft.results?.flatMap((result: { missing_information?: string[] }) => result.missing_information ?? []);
      expect(draft.status, `Assistant wage proposal status ${draft.status} (${missing?.join(", ") ?? ""})`).toBe("needs_confirmation");
      await expect(button(page, voiceCopy("ur", "approve"))).toBeVisible();
      await expect(exact(page, amount + ".00").or(exact(page, amount))).toBeVisible();
    }, dashboard);
    const wage = await step(8, "Approve the wage in Urdu", async () => {
      const result = responseFor(page, /\/api\/v1\/agent\/confirm$/);
      await click(voiceCopy("ur", "approve"));
      expect((await envelope(await result)).status).toBe("success");
    }, proposed);

    const english = await step(9, "Review the recorded wage in Diary after switching to English", async () => {
      await click(voiceCopy("ur", "back"));
      await pick("Change language");
      await pick("Type or choose instead");
      await pick("English");
      await expect(page.locator("html")).toHaveAttribute("lang", "en-PK");
      await expect(page.getByText(/Factory worker/).first()).toBeVisible();
      signedIn = true;
      await click("Diary");
      expect(wage, "A wage must have been confirmed in step 8").toBe(true);
      await expect(button(page, `Edit Record ${date}`).filter({ hasText: /Payment.*1234/ })).toBeVisible();
    }, dashboard);
    if (!signedIn && profile) {
      // Recover navigation after a provider failure so independent checks can still run.
      await page.goto("/?screen=home");
      signedIn = await button(page, ur("Open profile")).or(button(page, "Open profile")).isVisible()
        || await button(page, ur("Open profile")).or(button(page, "Open profile")).waitFor({ timeout: 12_000 }).then(() => true, () => false);
      if (signedIn && await button(page, ur("Change language")).isVisible()) {
        await pick("Change language");
        await pick("Type or choose instead");
        await pick("English");
        await expect(page.locator("html")).toHaveAttribute("lang", "en-PK");
      }
    }

    await step(10, "Check monthly earnings against the confirmed wage", async () => {
      await click("Monthly Earnings");
      await expect(exact(page, "Days worked")).toBeVisible();
      await expect(page.getByText(/1,?234(?:\.00)?/).first()).toBeVisible();
    }, english);

    await step(11, "Ask a rights question and verify a rendered official legal reference", async () => {
      await page.goto("/?screen=assistant");
      await expect(button(page, voiceCopy("en", "speak"))).toBeVisible();
      const answer = await send(page, "en", "What is the usual payday deadline under section 5 of the Payment of Wages Act, 1936 in Punjab, Pakistan? Cite the official law and section.");
      expect(answer.status, "Rights answer status").toBe("success");
      await expect(page.getByRole("link").filter({ hasText: /payment of wages act/i }).first(),
        "The assistant should render a verified legal citation").toBeVisible();
    }, signedIn);

    const uploaded = await step(12, "Upload an original synthetic PNG receipt", async () => {
      await page.goto("/?screen=complaints");
      const chooser = page.waitForEvent("filechooser");
      await click("Choose evidence file");
      await (await chooser).setFiles(await receipt(page, date));
      await input(page, "File title (optional)").fill(receiptTitle);
      await click("Salary receipt");
      const upload = responseFor(page, /\/api\/v1\/evidence\/upload$/);
      await click("Upload evidence");
      await envelope(await upload);
      await expect(button(page, "Analyse evidence")).toBeVisible();
    }, signedIn);
    await step(13, "Analyse the receipt and save a reviewed field", async () => {
      const result = responseFor(page, /\/api\/v1\/evidence\/analyse$/);
      await click("Analyse evidence");
      const extraction = await envelope(await result);
      expect(extraction.fields?.length, "Extracted fields").toBeGreaterThan(0);
      await expect(page.getByRole("heading", { name: "Extraction review" })).toBeVisible();
      const expected = [date, amount, agreed, "Example Test Workshop"];
      const index = extraction.fields.findIndex((field: { readable: boolean; value?: string }) =>
        field.readable && field.value && expected.includes(field.value.replaceAll(",", "").replace(/\.00$/, "")));
      expect(index, "At least one field matches the synthetic receipt").toBeGreaterThanOrEqual(0);
      await button(page, "Confirm").nth(index).click();
      const review = responseFor(page, /\/extractions\/[^/]+\/review$/);
      await click("Save field decisions");
      await envelope(await review);
      await expect(exact(page, "Confirmed").first()).toBeVisible();
    }, uploaded);
    const investigated = await step(14, "Investigate the wage dispute and inspect findings", async () => {
      await click("Prepare complaint");
      await input(page, "Start date (YYYY-MM-DD)").fill(date);
      await input(page, "End date (YYYY-MM-DD)").fill(date);
      await input(page, "Your account of what happened").fill("Synthetic acceptance test: the agreed daily wage was only partly paid.");
      if (uploaded) await click(receiptTitle);
      const result = responseFor(page, /\/api\/v1\/complaints\/investigate$/);
      await click("Investigate");
      await envelope(await result);
      await expect(page.getByRole("heading", { name: "Investigation findings" })).toBeVisible();
    }, uploaded);
    const drafted = await step(15, "Generate and review the complaint draft", async () => {
      const result = responseFor(page, /\/api\/v1\/complaints\/generate$/);
      await click("Generate draft");
      await envelope(await result);
      await expect(page.getByRole("heading", { name: "Draft content" })).toBeVisible();
      await expect(exact(page, "Add the worker and employer names before approval.")).toBeVisible();
      await expect(button(page, "Review this version")).toBeDisabled();
      await click("Edit draft");
      await input(page, "Employer name").fill("Example Test Workshop");
      await click("Save edits");
      await click("Review this version");
      await expect(button(page, "I approve this exact version")).toBeVisible();
    }, investigated);
    const approved = await step(16, "Approve the exact reviewed complaint version", async () => {
      const result = responseFor(page, /\/complaints\/[^/]+\/approve$/);
      await click("I approve this exact version");
      const saved = await envelope(await result);
      expect(saved.status).toBe("approved");
      if (saved.authority?.verification_status === "verified") portalUrl = saved.authority.portal_url;
    }, drafted);
    await step(17, "Download and inspect the complaint PDF", async () => {
      const download = page.waitForEvent("download", { timeout: 30_000 });
      await click("Download complaint PDF");
      const file = await download;
      const pdf = await readFile((await file.path())!);
      expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
    }, approved);
    const portal = await step(18, "Verify and open the official portal", async () => {
      await expect(page.getByRole("heading", { name: "Verified authority" })).toBeVisible();
      expect(Boolean(portalUrl), "The approved complaint must have a verified portal").toBe(true);
      const destination = new URL(portalUrl!);
      expect(destination.protocol === "https:" && destination.hostname.endsWith(".gov.pk")).toBe(true);
      const [navigation, popup] = await Promise.all([
        page.context().waitForEvent("request", {
          predicate: request => request.isNavigationRequest() && request.url() === destination.href,
          timeout: 20_000,
        }),
        page.waitForEvent("popup", { timeout: 20_000 }),
        click("Open official portal"),
      ]);
      expect(navigation.method()).toBe("GET");
      const reply = await navigation.response();
      if (!reply?.ok()) console.info("The browser opened the verified URL but could not load the external page.");
      await popup.close();
    }, approved);
    const submitted = await step(19, "Record simulated worker submission and a synthetic reference", async () => {
      // The portal is opened in step 18. All test writes below are to the disposable HaqMera case.
      await click("I submitted the complaint myself");
      await click("Confirm");
      await input(page, "Official reference").fill(reference);
      const result = responseFor(page, /\/complaints\/[^/]+\/reference$/);
      await click("Save official reference");
      await envelope(await result);
      await expect(exact(page, reference)).toBeVisible();
    }, approved && portal);
    await step(20, "Track the complaint timeline and reference in My Cases", async () => {
      await page.goto("/?screen=cases");
      await page.getByRole("button", { name: /^Unpaid wages ·/i }).click();
      await expect(page.getByRole("heading", { name: "Case timeline" })).toBeVisible();
      if (submitted) await expect(exact(page, reference).first()).toBeVisible();
    }, approved);
    await step(21, "Open notifications and verify quiet mode survives a reload", async () => {
      await page.goto("/?screen=notifications");
      await expect(page.getByRole("heading", { name: "Notifications" })).toBeVisible();
      await expect(page.getByText(/No notifications|Unread|Mark read/i).first()).toBeVisible();
      await page.goto("/?screen=settings");
      await click("Privacy & Quiet Mode");
      await page.getByRole("switch", { name: "Quiet mode" }).click();
      await click("Save quiet mode");
      await expect(exact(page, "Saved.")).toBeVisible();
      await page.reload();
      await click("Privacy & Quiet Mode");
      await expect(page.getByRole("switch", { name: "Quiet mode" })).toBeChecked();
    }, signedIn);
  } finally {
    await step(22, "Delete the throwaway account and its backend data", async () => {
      if (registrationStatus != null && registrationStatus >= 400 && registrationStatus < 500) {
        await page.goto("/");
        console.info("Firebase rejected registration before creating an account.");
        return;
      }
      let token = await page.evaluate(() => JSON.parse(localStorage.getItem("haqmera.auth.v1") ?? "null")?.idToken as string | undefined).catch(() => undefined);
      try {
        if (signedIn) {
          await page.goto("/?screen=settings");
          await click("Delete My Data");
          await input(page, "Confirmation phrase").fill("DELETE MY ACCOUNT");
          page.once("dialog", dialog => void dialog.accept());
          const result = responseFor(page, /\/api\/v1\/account$/, "DELETE");
          await click("Delete account permanently");
          expect((await envelope(await result)).auth_account_deleted).toBe(true);
          await expect(button(page, "Create account")).toBeVisible();
          return;
        }
      } catch {
        console.info("UI deletion could not be verified. Checking cleanup through the proxy.");
      }
      const deadline = { timeout: 15_000 };
      if (!token) {
        const login = await request.post("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword", {
          ...deadline, params: { key: firebaseKey! }, data: { email, password, returnSecureToken: true },
        });
        token = (await login.json().catch(() => undefined))?.idToken;
        expect(Boolean(token), "Could not recover the test session for cleanup").toBe(true);
      }
      const removed = await request.delete("/api/v1/account", {
        ...deadline, headers: { Authorization: `Bearer ${token}` }, data: { confirmation: "DELETE MY ACCOUNT" },
      });
      const result = await removed.json().catch(() => undefined);
      expect(removed.ok() && result?.data?.auth_account_deleted === true,
        `Account cleanup HTTP ${removed.status()} ${result?.error?.code ?? ""}`).toBe(true);
    }, registrationAttempted);
  }
  expect(failures, "Failed acceptance steps").toEqual([]);
});
