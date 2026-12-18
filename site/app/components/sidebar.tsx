import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import { CATEGORIES, PROVIDER_GROUPS, PROVIDERS } from "../content/catalog.ts";
import { REPOSITORY_URL, to } from "../site.ts";
import { SearchButton } from "./search.tsx";

// GitHub's mark from Octicons 3f36397, icons/mark-github-16.svg. See THIRD_PARTY_NOTICES.md.
export const GITHUB_MARK =
  "M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656";

export function GitHubLink() {
  return (
    <a
      className="repo-link"
      href={REPOSITORY_URL}
      target="_blank"
      rel="noopener noreferrer"
      aria-label="Decline on GitHub"
      aria-describedby="external"
      title="Decline on GitHub"
    >
      <svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true">
        <path d={GITHUB_MARK} />
      </svg>
    </a>
  );
}

/** The sections the sidebar lists while one of these pages is open. */
const ON_PAGE: Record<string, Record<string, Record<string, string>>> = {
  "install/": {
    "Install and run": {
      Packages: "packages",
      "Offline installs": "offline",
      "Command line": "cli",
      MCP: "mcp",
      "HTTP API": "local-api",
      Docker: "container",
      "Versioned URLs": "http-pins",
    },
  },
  "docs/": {
    "SDK recipes": {
      "JavaScript SDK inputs": "sdk-replies",
      Stripe: "stripe-snapshot",
      Braintree: "braintree-sale",
      Square: "square-payment-errors",
      AffiniPay: "affinipay-failed-charge",
      Plaid: "plaid-auth-error",
      Dwolla: "dwolla-transfer-failure",
      Adyen: "adyen-checkout",
    },
    "Usage reference": {
      "Decide a next step": "decide",
      "Inspect a response": "http-inspect",
      "MCP setup": "mcp",
      "Integration patterns": "response-contract",
      "Merchant test vectors": "merchant-test-vectors",
    },
  },
  "reference/": {
    Functions: {
      lookup: "lookup",
      inspect: "inspect",
      inspectBatch: "inspect-batch",
      detectAndInspect: "detect-and-inspect",
      decide: "decide",
      customerText: "customer-text",
      processors: "processors",
    },
    Contract: {
      "Returned fields": "outputs",
      "Enum values": "enums",
      "Error shapes": "errors",
      "Provider operations": "provider-operations",
    },
  },
};

/** The HTTP methods of the routes that serve a function, beside it in the API Reference's list. */
const METHODS: Record<string, string[]> = {
  "reference/#lookup": ["GET"],
  "reference/#inspect": ["POST"],
  "reference/#inspect-batch": ["POST"],
  "reference/#detect-and-inspect": ["POST"],
  "reference/#decide": ["GET", "POST"],
};

/** The open page's address, relative to the site root. */
function usePage() {
  return useLocation().pathname.slice(1);
}

function SidebarLink({ path, children }: { path: string; children: string }) {
  const current = usePage() === path;
  return (
    <a href={to(path)} aria-current={current ? "page" : undefined}>
      {children}
    </a>
  );
}

function NavSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="nav-section">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

/**
 * On narrow screens the navigation is a native popover that the Menu button opens. Wide screens
 * show it in place. Neither needs a script.
 */
export function Sidebar() {
  const nav = useRef<HTMLElement>(null);
  const page = usePage();

  // Browsers without `scroll-initial-target` start long lists at the top. Center the current page.
  useEffect(() => {
    if (CSS.supports("scroll-initial-target: nearest")) return;
    const current = nav.current?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!current) return;
    nav.current!.scrollTop = current.offsetTop + (current.offsetHeight - nav.current!.clientHeight) / 2;
  }, []);

  // A menu left open while the window widens would cover the page.
  useEffect(() => {
    const wide = matchMedia("(min-width: 52.01rem)");
    const close = () => nav.current!.hidePopover();
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);

  return (
    <aside className="sidebar">
      <div className="brand-row">
        <a className="brand" href={to("")} aria-label="Decline">
          <span className="wordmark" />
        </a>
        <GitHubLink />
      </div>
      <SearchButton />
      <button type="button" className="menu-toggle" popoverTarget="sections">
        Menu
      </button>
      <nav
        id="sections"
        ref={nav}
        popover="auto"
        aria-label="Documentation"
        onClick={(event) => {
          if (nav.current?.matches(":popover-open") && (event.target as Element).closest("a")) {
            nav.current.hidePopover();
          }
        }}
      >
        <NavSection title="Getting Started">
          <SidebarLink path="">Overview</SidebarLink>
          <SidebarLink path="install/">Install</SidebarLink>
          <SidebarLink path="docs/">API &amp; Client Usage</SidebarLink>
          <SidebarLink path="reference/">API Reference</SidebarLink>
          {page !== "reference/" && (
            <ul>
              <li>
                <a href={to("reference/#calls")}>Public Calls &amp; Parameters</a>
              </li>
              <li>
                <a href={to("reference/#outputs")}>Output Fields, Enums &amp; Error Shapes</a>
              </li>
            </ul>
          )}
          {Object.entries(ON_PAGE[page] ?? {}).map(([title, links]) => (
            <div key={title} className="on-page">
              <h3>{title}</h3>
              <ul>
                {Object.entries(links).map(([text, anchor]) => (
                  <li key={anchor}>
                    <a href={`#${anchor}`}>
                      {text}
                      {METHODS[`${page}#${anchor}`]?.map((method) => (
                        <span key={method} className="method">
                          {method}
                        </span>
                      ))}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </NavSection>
        <NavSection title="Decline Categories">
          {Object.entries(CATEGORIES).map(([slug, { title }]) => (
            <SidebarLink key={slug} path={`categories/${slug}/`}>
              {title}
            </SidebarLink>
          ))}
        </NavSection>
        <NavSection title="Providers &amp; Standards">
          {Object.entries(PROVIDER_GROUPS).map(([group, members]) => (
            <div key={group}>
              <h3>{group}</h3>
              {PROVIDERS.filter(({ id }) => id in members).map(({ slug, name }) => (
                <SidebarLink key={slug} path={`providers/${slug}/`}>
                  {name}
                </SidebarLink>
              ))}
            </div>
          ))}
        </NavSection>
      </nav>
    </aside>
  );
}
