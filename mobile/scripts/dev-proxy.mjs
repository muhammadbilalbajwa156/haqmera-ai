#!/usr/bin/env node
/**
 * Same-origin development server: serves the exported web app (dist/) or forwards to the Expo dev server,
 * and proxies /api/* (HTTP and the Live WebSocket) to the HaqMera backend. The app calls relative /api/v1,
 * so no CORS configuration is needed on the backend. Production hosting can do the same with a rewrite.
 *
 *   HAQMERA_API_ORIGIN=http://127.0.0.1:8000 node scripts/dev-proxy.mjs
 * Options: PORT (default 3000), STATIC_DIR (default dist), EXPO_DEV_ORIGIN (e.g. http://localhost:8081).
 */
import { createReadStream, existsSync, statSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import https from "node:https";
import path from "node:path";
import tls from "node:tls";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT ?? 3000);
const HOST = process.env.HOST ?? (process.env.NODE_ENV === "production" ? "0.0.0.0" : "127.0.0.1");
const API = origin(process.env.HAQMERA_API_ORIGIN ?? (process.env.NODE_ENV === "production" ? "" : "http://127.0.0.1:8000"), "HAQMERA_API_ORIGIN");

function origin(value, setting) {
  const url = URL.parse(value);
  if (!url || !["http:", "https:"].includes(url.protocol) || url.origin !== value) {
    throw new Error(`${setting} must be an HTTP(S) origin with no path or credentials.`);
  }
  return url;
}
const STATIC = path.resolve(here, "..", process.env.STATIC_DIR ?? "dist");
const DEV = process.env.EXPO_DEV_ORIGIN ? origin(process.env.EXPO_DEV_ORIGIN, "EXPO_DEV_ORIGIN") : null;
const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".ttf": "font/ttf",
  ".woff": "font/woff", ".woff2": "font/woff2", ".map": "application/json", ".wasm": "application/wasm",
};
const HOP = new Set(["connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
  "transfer-encoding", "upgrade", "host", "origin"]);
const BACKEND_PAGES = new Set(["/ready", "/health", "/setup", "/admin", "/docs", "/docs/oauth2-redirect", "/openapi.json"]);

function forward(req, res, target) {
  const client = target.protocol === "https:" ? https : http;
  const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => !HOP.has(k.toLowerCase())));
  headers.host = target.host;
  const upstream = client.request(
    { protocol: target.protocol, hostname: target.hostname, port: target.port || undefined, method: req.method,
      path: req.url, headers },
    (reply) => {
      res.writeHead(reply.statusCode ?? 502, reply.headers);
      reply.pipe(res);
    },
  );
  upstream.on("error", () => {
    if (!res.headersSent) res.writeHead(502, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: false, data: null, error: { code: "UPSTREAM_UNAVAILABLE", message: "Backend unreachable.", retryable: true } }));
  });
  req.pipe(upstream);
}

function serveStatic(req, res) {
  let clean;
  try {
    clean = decodeURIComponent((req.url ?? "/").split("?")[0]);
  } catch {
    return res.writeHead(400).end();
  }
  if (clean.includes("\0")) return res.writeHead(400).end();
  let file = path.resolve(STATIC, `.${clean}`);
  if (file !== STATIC && !file.startsWith(STATIC + path.sep)) return res.writeHead(403).end();
  if (!existsSync(file) || statSync(file).isDirectory()) {
    const index = path.join(file, "index.html");
    file = existsSync(index) ? index : path.join(STATIC, "index.html"); // single-page app fallback
  }
  if (!existsSync(file)) return res.writeHead(404).end("Run `npm run build:web` first.");
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" });
  createReadStream(file).pipe(res);
}

const server = http.createServer((req, res) => {
  const pathname = (req.url ?? "").split("?")[0];
  if (BACKEND_PAGES.has(pathname) || pathname.startsWith("/api/") || pathname.startsWith("/manage-assets/")) {
    return forward(req, res, API);
  }
  if (DEV) return forward(req, res, DEV);
  serveStatic(req, res);
});

// WebSocket upgrade for /api/v1/voice/live: tunnel raw bytes to the backend over TLS.
server.on("upgrade", (req, socket, head) => {
  if (!(req.url ?? "").startsWith("/api/")) return socket.destroy();
  const secure = API.protocol === "https:";
  const port = Number(API.port || (secure ? 443 : 80));
  const connect = secure
    ? (cb) => tls.connect({ host: API.hostname, port, servername: API.hostname }, cb)
    : (cb) => net.connect({ host: API.hostname, port }, cb);
  const upstream = connect(() => {
    const lines = [`${req.method} ${req.url} HTTP/1.1`, `Host: ${API.host}`];
    for (const [key, value] of Object.entries(req.headers)) {
      if (key.toLowerCase() === "host") continue;
      if (key.toLowerCase() === "origin") lines.push(`Origin: ${API.origin}`); // backend accepts same-host origin
      else lines.push(`${key}: ${value}`);
    }
    upstream.write(lines.join("\r\n") + "\r\n\r\n");
    if (head?.length) upstream.write(head);
    socket.pipe(upstream).pipe(socket);
  });
  upstream.on("error", () => socket.destroy());
  socket.on("error", () => upstream.destroy());
});

server.listen(PORT, HOST, () => {
  console.log(`HaqMera web on http://localhost:${server.address().port} → API ${API.origin}${DEV ? `, app from ${DEV.origin}` : `, app from ${STATIC}`}`);
});
