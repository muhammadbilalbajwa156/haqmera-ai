import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { dirname, join, relative, resolve, extname } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");
const publicDir = join(root, "public");
const mime = {
  ".png": "image/png",
  ".ttf": "font/ttf",
  ".woff2": "font/woff2",
  ".svg": "image/svg+xml",
};
function files(path) {
  return readdirSync(path, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? files(join(path, entry.name))
      : [join(path, entry.name)],
  );
}
function data(path) {
  return `data:${mime[extname(path)] ?? "application/octet-stream"};base64,${readFileSync(path).toString("base64")}`;
}
const index = readFileSync(join(dist, "index.html"), "utf8");
const match = index.match(/<script\s+src="([^"]+)"\s+defer><\/script>/);
if (!match)
  throw new Error("Export the Expo web app before building its showcase.");
let bundle = readFileSync(join(dist, match[1].replace(/^\//, "")), "utf8");
let assets = 0;
for (const file of files(join(dist, "assets"))) {
  const url = "/" + relative(dist, file).split("\\").join("/");
  if (bundle.includes(url)) {
    bundle = bundle.split(url).join(data(file));
    assets++;
  }
}
const app = index.replace(
  match[0],
  () => `<script>${bundle.replace(/<\/script/gi, "<\\/script")}</script>`,
);
writeFileSync(join(dist, "app-standalone.html"), app);
let css = readFileSync(join(publicDir, "showcase/theme.css"), "utf8");
css = css.replace(
  /url\((["']?)([^)"']+\.(?:ttf|woff2))\1\)/g,
  (whole, quote, url) =>
    url.startsWith("data:")
      ? whole
      : `url("${data(resolve(publicDir, "showcase", url))}")`,
);
const js = readFileSync(join(publicDir, "showcase/preview.js"), "utf8");
let shell = readFileSync(join(publicDir, "showcase.html"), "utf8");
shell = shell.replace(
  /<link\s+rel="stylesheet"\s+href="showcase\/theme\.css"\s*\/>/,
  () => `<style>${css}</style>`,
);
shell = shell.replace(
  /^[\t ]*<script\s+src="showcase\/preview\.js"\s+defer><\/script>/m,
  "",
);
shell = shell.replace('src="/"', 'src="about:blank"');
const payload = JSON.stringify(app).replace(/</g, "\\u003c");
const demo = readFileSync(join(publicDir, "showcase/demo.json"), "utf8").replace(/</g, "\\u003c");
const fontNotices = ["Inter-LICENSE.txt", "NotoNaskhArabic-OFL.txt"]
  .map((name) => readFileSync(join(publicDir, "showcase", name), "utf8"))
  .join("\n\n");
shell = shell.replace(
  "</body>",
  () =>
    `<script type="text/plain" id="font-license-notices">${fontNotices.replace(/<\/script/gi, "<\\/script")}</script><script type="application/json" id="haqmera-app-payload">${payload}</script><script type="application/json" id="haqmera-demo-payload">${demo}</script><script>${js.replace(/<\/script/gi, "<\\/script")}</script></body>`,
);
writeFileSync(join(dist, "showcase-standalone.html"), shell);
console.log(
  `Built interactive showcase with ${assets} embedded app assets (${Buffer.byteLength(shell).toLocaleString()} bytes).`,
);
