import { cp, readdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { MOVED, MOVED_ANCHORS } from "./app/pages.ts";
import { POLICY, SITE_URL } from "./app/site.ts";

const DOCS = join(import.meta.dirname, "../docs");

/** Published files that are not pages. Their addresses stay the same. */
const FILES = [
  "examples",
  "icon.png",
  "merchant-test-vectors.json",
  "v1",
  "wordmark.png",
  "wordmark.webp",
];

/** The link preview image, drawn for the new homepage by social-card/render.py. */
const CARD = join(import.meta.dirname, "social-card/social-card.png");

const BASE = "/decline/";

/**
 * A page at an old address that sends visitors on to the new one. The script is a file, so the policy stays strict.
 * `anchors` lists the sections that moved to another page, which their fragments lead to instead.
 */
function forwarding(page: string, anchors: Record<string, string> = {}) {
  const href = BASE + page;
  const moved = Object.fromEntries(Object.entries(anchors).map(([anchor, to]) => [anchor, BASE + to]));
  const attribute = JSON.stringify(moved).replaceAll("&", "&amp;").replaceAll('"', "&quot;");
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${POLICY}; script-src 'self'">
<meta name="referrer" content="no-referrer">
<meta name="robots" content="noindex">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Moved · Decline</title>
<link rel="canonical" href="${SITE_URL}${page}">
<noscript><meta http-equiv="refresh" content="0; url=${href}"></noscript>
<script src="${BASE}forward.js" data-to="${href}" data-anchors="${attribute}"></script>
</head>
<body>
<p>This page is now at <a href="${href}">${SITE_URL}${page}</a>.</p>
</body>
</html>
`;
}

/** Turn the build into the folder GitHub Pages serves at /decline/. */
export async function finish(buildDirectory: string) {
  const out = join(buildDirectory, "client");

  // Pages are written under the base path, while assets are written beside it.
  const pages = join(out, "decline");
  await rm(join(out, "index.html"), { force: true });
  for (const name of await readdir(pages)) await rename(join(pages, name), join(out, name));
  await rm(pages, { recursive: true });

  // Pages are separate documents, so nothing requests the data files for in-app navigation.
  for (const file of await readdir(out, { recursive: true })) {
    if (file.endsWith(".data")) await rm(join(out, file));
  }
  await rm(join(out, ".vite"), { recursive: true, force: true });

  for (const name of FILES) await cp(join(DOCS, name), join(out, name), { recursive: true });
  await cp(CARD, join(out, "social-card.png"));

  for (const [old, page] of Object.entries(MOVED)) await writeFile(join(out, old), forwarding(page, MOVED_ANCHORS[old]));

  // GitHub Pages serves 404.html at every missing address, so the page goes without its scripts.
  const missing = join(out, "404");
  const notFound = (await readFile(join(missing, "index.html"), "utf8"))
    .replace(/<link rel="modulepreload"[^>]*>/g, "")
    .replace(/<script\b[^>]*>.*?<\/script>/gs, "")
    .replace(/; script-src 'self'[^"]*/, "; script-src 'self'");
  if (/<script|modulepreload/.test(notFound)) throw new Error("404.html still loads scripts.");
  await writeFile(join(out, "404.html"), notFound);
  await rm(missing, { recursive: true });
}
