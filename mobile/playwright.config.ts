import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  use: {
    timezoneId: "Asia/Karachi",
    baseURL: "http://127.0.0.1:3000",
    viewport: { width: 390, height: 732 },
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
    },
  },
  webServer: {
    // Export before starting the server so test navigation never waits for Metro compilation.
    command: "npx expo export --platform web --output-dir dist/playwright && npm run serve",
    url: "http://127.0.0.1:3000",
    reuseExistingServer: true,
    env: { EXPO_OFFLINE: "1", STATIC_DIR: "dist/playwright" },
    timeout: 120_000,
  },
});
