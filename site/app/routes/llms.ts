import { llms } from "../files.server.ts";

/** Written to llms.txt when the site is built. Every page links to it as a plain-text description. */
export function loader() {
  return new Response(llms(), { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
