import { PageHeader } from "../components/page-header.tsx";
import { ClientLookup, Mcp } from "../docs/clients.tsx";
import { Contract } from "../docs/contract.tsx";
import { COVERAGE } from "../docs/coverage.server.ts";
import { Decisions } from "../docs/decisions.tsx";
import { Inspection } from "../docs/inspection.tsx";
import { Discovery, RestRequest } from "../docs/local-api.tsx";
import { PREVIEWS } from "../docs/previews.server.ts";
import { ProviderSdks } from "../docs/provider-sdks.tsx";
import { RESULTS } from "../docs/results.server.ts";
import { CODE, DETECT_PRINTS, STATUS_CODES } from "../docs/samples.server.ts";
import { CALL_SETUP, RETURNS, shape } from "../returns/returns.server.ts";
import { pageMeta, to } from "../site.ts";
import type { Route } from "./+types/docs";

export function loader() {
  return {
    code: CODE,
    results: RESULTS,
    previews: PREVIEWS,
    coverage: COVERAGE,
    statusCodes: STATUS_CODES,
    returns: { decide: RETURNS.decide },
    setup: CALL_SETUP,
    detectPrints: DETECT_PRINTS,
    shapes: {
      batchItemInvalid: shape("batch-item-invalid"),
      batchTooLarge: shape("batch-too-large"),
      decisionUnavailable: shape("decision-unavailable"),
      httpDecideUnknown: shape("http-decide-unknown"),
    },
  };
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
        Get the next step for a gateway response, or for one code in the field that produced it, with its
        sources. The JavaScript, Python and PHP clients run locally and return the same match as the
        self-hosted HTTP API.
      </p>
      <p>
        The curl examples call the self-hosted API at <code>{loaderData.setup.api}</code>. To start it, see{" "}
        <a href={to("install/#local-api")}>Install</a>.
      </p>
      <Decisions {...loaderData} />
      <RestRequest {...loaderData} />
      <ClientLookup {...loaderData} />
      <Discovery {...loaderData} />
      <Inspection {...loaderData} />
      <Mcp {...loaderData} />
      <ProviderSdks {...loaderData} />
      <Contract {...loaderData} />
    </>
  );
}
