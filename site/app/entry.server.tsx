import { createHash } from "node:crypto";
import { prerender } from "react-dom/static";
import { ServerRouter, type EntryContext } from "react-router";

const INLINE_SCRIPT = /<script(?![^>]*\ssrc=)[^>]*>(.*?)<\/script>/gs;
const POLICY_TAG = /<meta http-equiv="Content-Security-Policy" content="[^"]*/;
const SCRIPT_PRELOAD = '<link rel="modulepreload"';

/** Allow the inline blocks in this page by their exact hashes, and nothing else inline. */
function lockScripts(html: string) {
  if (!POLICY_TAG.test(html)) throw new Error("This page has no security policy to add its script hashes to.");
  const hashes = [...html.matchAll(INLINE_SCRIPT)].map(
    ([, code]) => ` 'sha256-${createHash("sha256").update(code!).digest("base64")}'`,
  );
  return html.replace(POLICY_TAG, (tag) => `${tag}; script-src 'self'${hashes.join("")}`);
}

export default async function handleRequest(
  request: Request,
  status: number,
  headers: Headers,
  context: EntryContext,
) {
  const { prelude } = await prerender(<ServerRouter context={context} url={request.url} />);
  const page = await new Response(prelude).text();
  // Pages read well without scripts, so on a slow connection the text and styles should arrive first.
  const html = page.replaceAll(SCRIPT_PRELOAD, `${SCRIPT_PRELOAD} fetchpriority="low"`);
  headers.set("Content-Type", "text/html; charset=utf-8");
  // The development server injects its own scripts and styles, so only built pages carry the policy.
  return new Response(import.meta.env.PROD ? lockScripts(html) : html, { status, headers });
}
