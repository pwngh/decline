import { catalogFile } from "../catalog.server.ts";

/** Written to catalog.json when the site is built, for comparisons and inspection in the browser. */
export function loader() {
  return new Response(catalogFile(), { headers: { "Content-Type": "application/json; charset=utf-8" } });
}
