import { sitemap } from "../files.server.ts";

/** Written to sitemap.xml when the site is built. */
export function loader() {
  return new Response(sitemap(), { headers: { "Content-Type": "application/xml; charset=utf-8" } });
}
