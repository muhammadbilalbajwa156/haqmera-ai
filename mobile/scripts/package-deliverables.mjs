import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const mobile = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const destination = resolve(mobile, "../deploy");
const notices = [
  join(mobile, "assets/NotoNaskhArabic-OFL.txt"),
  join(mobile, "public/showcase/Inter-LICENSE.txt"),
  join(mobile, "public/showcase/SpaceGrotesk-OFL.txt"),
]
  .map((path) => readFileSync(path, "utf8"))
  .join("\n\n");
const versions = [
  {
    folder: "judges-preview",
    source: "showcase-standalone.html",
    description:
      "Judges' preview with the interactive phone, instructions and screen controls.",
  },
  {
    folder: "app-only",
    source: "app-standalone.html",
    description:
      "The app alone, without the surrounding phone or presentation page.",
  },
];
const files = versions.map(({ folder, source, description }) => {
  let html = readFileSync(join(mobile, "dist", source), "utf8");
  if (folder === "app-only") {
    html = html.replace(
      "</body>",
      () =>
        `<script type="text/plain" id="font-license-notices">${notices.replace(/<\/script/gi, "<\\/script")}</script></body>`,
    );
  }
  const output = join(destination, folder, "index.html");
  mkdirSync(dirname(output), { recursive: true });
  writeFileSync(output, html);
  return {
    path: `${folder}/index.html`,
    description,
    bytes: Buffer.byteLength(html),
    sha256: createHash("sha256").update(html).digest("hex"),
  };
});
writeFileSync(
  join(destination, "manifest.json"),
  JSON.stringify({ format: "haqmera-static-deliverables-v1", files }, null, 2) +
    "\n",
);
console.log("Packaged both independent upload folders:");
for (const file of files)
  console.log(`${file.path} · ${file.bytes.toLocaleString()} bytes`);
