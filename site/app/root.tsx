import { Links, Meta, Outlet, Scripts } from "react-router";
import icon from "../../docs/icon.png";
import type { Route } from "./+types/root";
import { POLICY, to } from "./site.ts";
import "./styles/site.css";

export const links: Route.LinksFunction = () => [
  { rel: "icon", href: icon },
  { rel: "describedby", type: "text/plain", href: to("llms.txt") },
  // Hold the first paint until the heading has arrived, so the sidebar never shows on its own.
  { rel: "expect", href: "#page-heading", blocking: "render" },
];

export function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        {import.meta.env.PROD && (
          <meta httpEquiv="Content-Security-Policy" content={POLICY} suppressHydrationWarning />
        )}
        <meta name="referrer" content="no-referrer" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta name="color-scheme" content="light" />
        <Meta />
        <Links />
      </head>
      <body>
        <a className="skip-link" href="#content">
          Skip to content
        </a>
        <span id="external" hidden>
          Opens in a new tab.
        </span>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

export default function Root() {
  return <Outlet />;
}
