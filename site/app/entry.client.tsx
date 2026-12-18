import { startTransition, StrictMode } from "react";
import { hydrateRoot } from "react-dom/client";
import { HydratedRouter } from "react-router/dom";
import { keepEarlyInput } from "./inspect/early.ts";

const COMPARE = `${import.meta.env.BASE_URL}compare/`;

/**
 * Old addresses that still lead to a page. GitHub Pages serves a folder's page at its index.html address too,
 * and the old site shared comparisons as index.html?compare=…, where a comparison is now a page of its own.
 * Returns false when the visitor is sent on to another page.
 */
function settleAddress() {
  const path = location.pathname.replace(/\/index\.html$/, "/");
  if (path !== COMPARE && new URLSearchParams(location.search).has("compare")) {
    location.replace(COMPARE + location.search + location.hash);
    return false;
  }
  // The router finds the page by its address, so it must see the one the page was built for.
  if (path !== location.pathname) history.replaceState(history.state, "", path + location.search + location.hash);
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
