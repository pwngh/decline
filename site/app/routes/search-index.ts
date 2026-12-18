import { searchIndex } from "../catalog.server.ts";

/** Written to search-index.json when the site is built. The search dialog fetches it when opened. */
export function loader() {
  return Response.json(searchIndex());
}
