import { chromium } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const deliverables = process.argv.includes("--deliverables");
const showcasePath = deliverables
  ? resolve(root, "../deploy/judges-preview/index.html")
  : resolve(root, "dist/showcase-standalone.html");
const appPath = deliverables
  ? resolve(root, "../deploy/app-only/index.html")
  : resolve(root, "dist/app-standalone.html");
const browser = await chromium.launch({
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
});
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    timezoneId: "Asia/Karachi",
  });
  await context.setOffline(true);
  const page = await context.newPage();
  const errors = [],
    external = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    if (/^https?:/.test(request.url())) external.push(request.url());
  });
  // An opaque about:blank origin exercises the local-file message path without
  // requiring an HTTP server or a managed browser's file:// permissions.
  await page.setContent(await readFile(showcasePath, "utf8"), {
    waitUntil: "domcontentloaded",
    timeout: 30000,
  });
  await page.waitForSelector('body[data-ready="true"]', { timeout: 30000 });
  assert.equal(await page.evaluate(() => window.origin), "null");
  const phone = page.frameLocator("#app-frame");
  await phone.getByRole("button", { name: "Login / Register", exact: true }).waitFor();
  await page.getByText("Demo account details will be provided", { exact: true }).waitFor();
  await page.getByRole("button", { name: "اردو", exact: true }).click();
  await page.locator('body[data-language="ur"]').waitFor();
  assert.equal(await phone.locator("html").getAttribute("lang"), "ur-PK");
  await page.getByRole("button", { name: "پنجابی", exact: true }).click();
  await page.locator('body[data-language="pa"]').waitFor();
  assert.equal(await phone.locator("html").getAttribute("lang"), "pa-Arab-PK");
  await page.getByRole("button", { name: "English", exact: true }).click();
  await page.locator('body[data-language="en"]').waitFor();
  await page.getByRole("button", { name: "Diary", exact: true }).click();
  await page.getByText("Sign in on the phone to continue.", { exact: true }).waitFor();
  await phone.getByRole("button", { name: "Go back", exact: true }).click();
  await phone.getByRole("button", { name: "Login / Register", exact: true }).waitFor();
  await page.getByRole("tab", { name: "Technical Overview" }).click();
  await page.getByRole("tabpanel", { name: "Technical Overview" }).waitFor();
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  const app = await context.newPage();
  app.on("pageerror", (error) => errors.push(error.message));
  app.on("request", (request) => {
    if (/^https?:/.test(request.url())) external.push(request.url());
  });
  await app.setViewportSize({ width: 390, height: 844 });
  await app.setContent(await readFile(appPath, "utf8"), {
    waitUntil: "domcontentloaded",
    timeout: 30000,
  });
  assert.equal(await app.locator("#app-frame").count(), 0);
  assert.equal(await app.locator("#phone-controls").count(), 0);
  await app.getByRole("button", { name: "انگریزی", exact: true }).click();
  await app.getByRole("button", { name: "Login / Register", exact: true }).click();
  await app.getByRole("button", { name: "Go back", exact: true }).click();
  await app.getByRole("button", { name: "Login / Register", exact: true }).waitFor();
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  if (deliverables) {
    const { createHash } = await import("node:crypto");
    const manifest = JSON.parse(
      await readFile(resolve(root, "../deploy/manifest.json"), "utf8"),
    );
    assert.equal(manifest.files.length, 2);
    for (const file of manifest.files) {
      const content = await readFile(resolve(root, "../deploy", file.path));
      assert.equal(content.length, file.bytes);
      assert.equal(
        createHash("sha256").update(content).digest("hex"),
        file.sha256,
      );
    }
  }
  console.log(
    "App-only version passed offline: welcome, language selection, sign-in and Back, no external requests or page errors.",
  );
  console.log(
    "Standalone preview passed offline: opaque-origin bridge, Urdu and Punjabi, protected navigation, tabs, no external requests or page errors.",
  );
} finally {
  await browser.close();
}
