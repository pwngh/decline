import { cp, readdir, rename, rm } from "node:fs/promises";
import { join } from "node:path";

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
}
