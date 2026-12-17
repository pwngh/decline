import { Outlet } from "react-router";
import { dataVersion } from "../catalog.server.ts";
import { ExternalLink } from "../components/external-link.tsx";
import { Sidebar } from "../components/sidebar.tsx";
import { REPOSITORY_URL } from "../site.ts";
import type { Route } from "./+types/layout";

export function loader() {
  return { version: dataVersion };
}

/** The sidebar, page body and footer shared by every page except the homepage. */
export default function Layout({ loaderData: { version } }: Route.ComponentProps) {
  return (
    <div className="layout">
      <Sidebar />
      <main id="content">
        <Outlet />
        <footer>
          Catalog <code>{version}</code>
          {" · "}
          <ExternalLink href={`${REPOSITORY_URL}/issues/new`}>Report a problem</ExternalLink>
          {" · "}
          <ExternalLink href={`${REPOSITORY_URL}/blob/main/LICENSE`}>License</ExternalLink>
          {" · "}
          <ExternalLink href={`${REPOSITORY_URL}/blob/main/THIRD_PARTY_NOTICES.md`}>
            Third-party notices
          </ExternalLink>
        </footer>
      </main>
    </div>
  );
}
