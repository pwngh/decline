import { startTransition, StrictMode } from "react";
import { hydrateRoot } from "react-dom/client";
import { HydratedRouter } from "react-router/dom";
import { keepEarlyInput } from "./inspect/early.ts";

const COMPARE = `${import.meta.env.BASE_URL}compare/`;

/** The other names a comparison link can give its codes, in the order they are compared. */
const NAMED = ["a", "b", "c"];

/**
 * Old addresses that still lead to a page. GitHub Pages serves a folder's page at its index.html address too,
 * and the old site shared comparisons as index.html?compare=…, where a comparison is now a page of its own.
 * A comparison link can also name its codes as a, b and c, which the page reads as compare.
 * Returns false when the visitor is sent on to another page.
 */
function settleAddress() {
  const path = location.pathname.replace(/\/index\.html$/, "/");
  const query = new URLSearchParams(location.search);
  if (path !== COMPARE && query.has("compare")) {
    location.replace(COMPARE + location.search + location.hash);
    return false;
  }
  let search = location.search;
  // A link that names codes both ways stays as it is, and the comparison says it is invalid.
  if (path === COMPARE && !query.has("compare") && NAMED.some((name) => query.has(name))) {
    const ids = NAMED.flatMap((name) => query.getAll(name));
    for (const name of NAMED) query.delete(name);
    search = `?${new URLSearchParams([...ids.map((id) => ["compare", id]), ...query])}`;
  }
  // The router finds the page by its address, so it must see the one the page was built for.
  if (path !== location.pathname || search !== location.search) {
    history.replaceState(history.state, "", path + search + location.hash);
  }
  return true;
}

if (settleAddress()) {
  keepEarlyInput();
  startTransition(() => {
    hydrateRoot(
      document,
      <StrictMode>
        <HydratedRouter />
      </StrictMode>,
    );
  });
}
