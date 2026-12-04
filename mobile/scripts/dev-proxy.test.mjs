import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

test("serves the app and forwards the setup and admin consoles with their assets", { timeout: 10_000 }, async t => {
  const directory = await mkdtemp(path.join(tmpdir(), "haqmera-proxy-test-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(path.join(directory, "index.html"), "Expo app");
  const backend = createServer((req, res) => res.end(req.url));
  backend.listen(0, "127.0.0.1");
  t.after(() => backend.close());
  await once(backend, "listening");

  const child = spawn(process.execPath, [fileURLToPath(new URL("./dev-proxy.mjs", import.meta.url))], {
    env: {
      ...process.env,
      PORT: "0",
      HOST: "127.0.0.1",
      STATIC_DIR: directory,
      EXPO_DEV_ORIGIN: "",
      HAQMERA_API_ORIGIN: `http://127.0.0.1:${backend.address().port}`,
    },
    stdio: ["ignore", "pipe", "inherit"],
  });
  t.after(() => child.kill());
  const [startup] = await once(child.stdout, "data", { signal: AbortSignal.timeout(5_000) });
  const port = /http:\/\/localhost:(\d+)/.exec(startup.toString())?.[1];
  assert.ok(port);
  const origin = `http://127.0.0.1:${port}`;
  for (const url of ["/setup", "/admin", "/manage-assets/setup.js?v=1", "/docs", "/docs/oauth2-redirect", "/openapi.json"]) {
    const response = await fetch(origin + url);
    assert.equal(await response.text(), url);
  }
  assert.equal(await (await fetch(origin + "/?screen=home")).text(), "Expo app");
});
