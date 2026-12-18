import { PageHeader } from "../components/page-header.tsx";
import { RichTable } from "../components/table.tsx";
import { CommandLine, Mcp } from "../install/clients.tsx";
import { Hosting } from "../install/hosting.tsx";
import { HttpApi } from "../install/http-api.tsx";
import { INSTALL } from "../install/install.server.ts";
import { Offline, Packages } from "../install/packages.tsx";
import { pageMeta } from "../site.ts";
import type { Route } from "./+types/install";

export function loader() {
  return INSTALL;
}

export function meta() {
  return pageMeta(
    "Install",
    "Install Decline for JavaScript, Python or PHP, install it offline, or run its command line, MCP server and self-hosted HTTP API.",
    "install/",
  );
}

export default function Install({ loaderData }: Route.ComponentProps) {
  const { published, dataVersion, decideSince } = loaderData;
  return (
    <>
      <PageHeader section="Getting Started" title="Install" />
      <p className="lead">
        Add Decline to an app, a terminal, an AI agent or your own HTTP service. Each one runs locally on the
        catalog installed with it.
      </p>
      {published !== dataVersion && (
        <p>
          The published packages bundle catalog {published}. This page was built from catalog {dataVersion}.
          Rows marked {decideSince} or later need that release or a checkout.
        </p>
      )}
      <RichTable
        label="Ways to run Decline"
        columns={["You want to", "Go to", "Needs"]}
        rows={[
          ["Call it from app code", <a href="#packages">Install a package</a>, "npm, pip or Composer."],
          [
            "Install with no registry access",
            <a href="#offline">Install offline</a>,
            "A checkout or verified release archives.",
          ],
          [
            "Pipe responses through a shell",
            <a href="#cli">Run it from the command line</a>,
            "Node.js 22.12 or later.",
          ],
          ["Give an AI agent the tools", <a href="#mcp">Connect an MCP client</a>, "Node.js 22.12 or later."],
          [
            "Call it over HTTP from any language",
            <a href="#local-api">Run the self-hosted HTTP API</a>,
            "Node.js 22.12 or later and Git, or Git and Docker.",
          ],
        ]}
      />
      <Packages {...loaderData} />
      <Offline {...loaderData} />
      <CommandLine {...loaderData} />
      <Mcp {...loaderData} />
      <HttpApi {...loaderData} />
      <Hosting {...loaderData} />
    </>
  );
}
