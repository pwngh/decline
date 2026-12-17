import { PageHeader } from "../components/page-header.tsx";
import { Clients } from "../docs/clients.tsx";
import { Contract } from "../docs/contract.tsx";
import { COVERAGE } from "../docs/coverage.server.ts";
import { Decisions } from "../docs/decisions.tsx";
import { Hosting } from "../docs/hosting.tsx";
import { Inspection } from "../docs/inspection.tsx";
import { LocalApi } from "../docs/local-api.tsx";
import { PREVIEWS } from "../docs/previews.server.ts";
import { ProviderSdks } from "../docs/provider-sdks.tsx";
import { RESULTS } from "../docs/results.server.ts";
import { CODE, STATUS_CODES } from "../docs/samples.server.ts";
import { pageMeta } from "../site.ts";
import type { Route } from "./+types/docs";

export function loader() {
  return { code: CODE, results: RESULTS, previews: PREVIEWS, coverage: COVERAGE, statusCodes: STATUS_CODES };
}

export function meta() {
  return pageMeta(
    "API & Client Usage",
    "Look up an exact processor field, inspect a response and use its cited result in your application.",
    "docs/",
  );
}

export default function Docs({ loaderData }: Route.ComponentProps) {
  return (
    <>
      <PageHeader section="Getting Started" title="API &amp; Client Usage" />
      <p className="lead">
        Look up the code in the field that produced it. The local HTTP API and offline clients return the
        same match.
      </p>
      <LocalApi {...loaderData} />
      <Decisions {...loaderData} />
      <Inspection {...loaderData} />
      <Hosting {...loaderData} />
      <Clients {...loaderData} />
      <ProviderSdks {...loaderData} />
      <Contract {...loaderData} />
    </>
  );
}
