import { PageHeader } from "../components/page-header.tsx";
import { to } from "../site.ts";
import type { Route } from "./+types/not-found";

// finish.ts turns this page into 404.html without its scripts. GitHub Pages serves it at any missing address,
// where the scripts would find a different route than the one the page was written for.
export const meta: Route.MetaFunction = () => [
  { title: "Page not found · Decline" },
  { name: "robots", content: "noindex" },
];

export default function NotFound() {
  return (
    <div className="catalog-page">
      <PageHeader section="Decline" title="Page not found" />
      <p className="lead">Nothing is published at this address. The menu lists every provider and category.</p>
      <ul>
        <li>
          <a href={to("")}>Overview</a>
        </li>
        <li>
          <a href={to("install/")}>Install</a>
        </li>
        <li>
          <a href={to("docs/")}>API &amp; Client Usage</a>
        </li>
        <li>
          <a href={to("reference/")}>API Reference</a>
        </li>
      </ul>
    </div>
  );
}
