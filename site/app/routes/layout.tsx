import { Outlet } from "react-router";
import { dataVersion } from "../catalog.server.ts";
import { Footer } from "../components/footer.tsx";
import { Sidebar } from "../components/sidebar.tsx";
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
        <Footer version={version} />
      </main>
    </div>
  );
}
