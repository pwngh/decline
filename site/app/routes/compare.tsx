import type { Matched } from "@pwngh/decline";
import { useEffect, useRef } from "react";
import { useRevalidator, useRouteLoaderData } from "react-router";
import { loadCatalog } from "../browser/catalog.ts";
import { useCopy } from "../components/copy.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { PageHeader } from "../components/page-header.tsx";
import { openSearch } from "../components/search.tsx";
import { cardNote, isStop, label, PROVIDERS, rowId } from "../content/catalog.ts";
import { ACTIONS } from "../content/meanings.ts";
import { comparisonPath } from "../search/search.ts";
import { pageMeta, to } from "../site.ts";
import "../styles/compare.css";
import type { Route } from "./+types/compare";
import type { loader as layoutLoader } from "./layout.tsx";

/** A row id: `code:` and four parts, each with its unsafe bytes written as `~HH`. */
const ROW_ID = /^code(?::(?:[\w.-]|~[\dA-F]{2})+){4}$/;

interface Compared extends Matched {
  id: string;
  provider: string;
  path: string;
}

type Comparison =
  | { state: "empty" | "invalid" | "missing"; ids: string[] }
  | { state: "ready"; ids: string[]; records: Compared[]; dataVersion: string };

function readRowId(id: string) {
  try {
    const [processor = "", api = "", field = "", code = ""] = id
      .split(":")
      .slice(1)
      .map((part) => decodeURIComponent(part.replaceAll("~", "%")));
    return { processor, api, field, code };
  } catch {
    return undefined;
  }
}

/**
 * Static pages cannot know which codes a link names, so the comparison runs in the browser. The
 * catalog loads only for a link that names two or three distinct, well-formed rows.
 */
export async function clientLoader({ request }: Route.ClientLoaderArgs): Promise<Comparison> {
  const ids = new URL(request.url).searchParams.getAll("compare");
  if (!ids.length) return { state: "empty", ids };
  if (![2, 3].includes(ids.length) || new Set(ids).size !== ids.length) return { state: "invalid", ids };
  if (!ids.every((id) => ROW_ID.test(id))) return { state: "missing", ids };
  const { lookup, dataVersion } = await loadCatalog();
  const records: Compared[] = [];
  for (const id of ids) {
    const key = readRowId(id);
    const provider = PROVIDERS.find(({ id: processor }) => processor === key?.processor);
    const result = key && provider ? lookup(key) : undefined;
    // Only the row's own spelling of its id names a row on the provider's page.
    if (!key || !provider || !result || !("sources" in result) || rowId(key.processor, key.api, key.field, key.code) !== id) {
      return { state: "missing", ids };
    }
    records.push({ ...result, id, provider: provider.name, path: `providers/${provider.slug}/` });
  }
  return { state: "ready", ids, records, dataVersion };
}
clientLoader.hydrate = true as const;

export function meta() {
  return pageMeta(
    "Compare Codes",
    "Compare two or three payment codes side by side: what each means, the next step and the sources.",
    "compare/",
  );
}

const LEAD = "See two or three codes side by side: what each means, the next step and the sources.";

function Header() {
  return (
    <>
      <PageHeader section="Getting Started" title="Compare Codes" />
      <p className="lead">{LEAD}</p>
    </>
  );
}

export function HydrateFallback() {
  return (
    <>
      <Header />
      <p className="compare-status script-only" role="status">
        Loading the comparison…
      </p>
      <p className="no-script">
        The comparison runs in your browser and needs JavaScript. Each code’s provider page lists the same
        details and sources.
      </p>
    </>
  );
}

/** Set by Try again, so the comparison that replaces the button takes focus. */
let retried = false;

export function ErrorBoundary() {
  const revalidator = useRevalidator();
  return (
    <>
      <Header />
      <p className="compare-status" role="status">
        {revalidator.state === "loading" ? "Loading the comparison…" : "The catalog could not be loaded."}
      </p>
      <button
        type="button"
        className="compare-button"
        onClick={() => {
          retried = true;
          void revalidator.revalidate();
        }}
      >
        Try again
      </button>
    </>
  );
}

function NextStep({ record, shared }: { record: Compared; shared?: boolean }) {
  const note = cardNote(record);
  return (
    <p className={`compare-step${isStop(record) ? " compare-warning" : ""}`}>
      {shared && <b>Same next step</b>}
      {ACTIONS[record.baseAction]}
      {note && ` ${note}`}
    </p>
  );
}

const FIELDS = [
  ["Next step", "baseAction"],
  ["Card status", "cardStatus"],
  ["Meaning", "processorText"],
  ["Reason", "reason"],
  ["Field", "field"],
  ["API", "api"],
  ["Processor", "processor"],
  ["Error kind", "errorKind"],
  ["Audience", "audience"],
] as const;

export default function Compare({ loaderData }: Route.ComponentProps) {
  const layout = useRouteLoaderData<typeof layoutLoader>("routes/layout");
  const [copy, copyStatus] = useCopy();
  const overview = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (!retried || !overview.current) return;
    retried = false;
    overview.current.focus();
  });

  if (loaderData.state !== "ready") {
    const picks = loaderData.ids.filter((id) => ROW_ID.test(id));
    const message = {
      empty: "Choose two or three codes in search, then select Compare.",
      invalid: "This comparison link needs two or three distinct catalog rows. Search for codes to compare.",
      missing: "A linked code is missing from this catalog. Select two or three available codes to compare.",
    }[loaderData.state];
    return (
      <>
        <Header />
        <p className="compare-status" role="status">
          {message}
        </p>
        <button type="button" className="compare-button" onClick={() => openSearch({ picks })}>
          Search codes
        </button>
      </>
    );
  }

  const { records, ids, dataVersion } = loaderData;
  const [first] = records;
  // The same action with a different card instruction is a different next step.
  const shared = records.every((r) => r.baseAction === first!.baseAction && r.cardStatus === first!.cardStatus);
  const labels = records.map((record) =>
    records.some((other) => other !== record && other.processor === record.processor && other.code === record.code)
      ? [record.provider, record.api, record.field].join(" · ")
      : record.provider,
  );
  const firstWithReason = new Map(records.map((record) => [record.reason, record] as const).reverse());

  function codeLink(record: Compared) {
    return (
      <a href={to(`${record.path}#${record.id}`)} aria-label={[record.provider, record.api, record.field, record.code].join(" ")}>
        <code>{record.code}</code>
      </a>
    );
  }

  return (
    <>
      <Header />
      <div className="compare-tools">
        <button
          type="button"
          className="compare-button"
          onClick={() => void copy(new URL(comparisonPath(ids), location.href).href, "Comparison link copied.")}
        >
          Copy comparison link
        </button>
        <button type="button" className="compare-button secondary" onClick={() => openSearch({ picks: ids })}>
          Change codes
        </button>
      </div>
      {layout && layout.version !== dataVersion && (
        <p className="compare-status" role="status">
          {`This page was built with catalog ${layout.version}, and the comparison uses catalog ${dataVersion}. Reload the page to match them.`}
        </p>
      )}
      <section aria-labelledby="overview">
        <h2 id="overview" ref={overview} tabIndex={-1}>
          Overview
        </h2>
        <div className={`compare-overview count-${records.length}`}>
          {shared && <NextStep record={first!} shared />}
          {records.map((record) => (
            <article key={record.id}>
              <h3>
                {record.provider} {codeLink(record)}
              </h3>
              <code>{`${record.api} / ${record.field}`}</code>
              <strong>{label(record.reason)}</strong>
              <div>{record.processorText}</div>
              {!shared && <NextStep record={record} />}
            </article>
          ))}
        </div>
      </section>
      <section aria-labelledby="fields">
        <h2 id="fields">Fields and sources</h2>
        <div className={`compare-scroll count-${records.length}`} role="region" aria-label="Compared codes" tabIndex={0}>
          <table aria-label="Code comparison">
            <thead>
              <tr>
                <th scope="col">Code</th>
                {records.map((record, i) => (
                  <th key={record.id} scope="col">
                    {labels[i]} {codeLink(record)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {FIELDS.map(([name, key]) => (
                <tr key={key}>
                  <th scope="row">{name}</th>
                  {records.map((record, i) => (
                    <td
                      key={record.id}
                      className={key === "baseAction" && isStop(record) ? "warning" : undefined}
                      data-record={`${labels[i]} · ${record.code}`}
                    >
                      {key === "processorText" ? (
                        record.processorText
                      ) : key === "reason" && firstWithReason.get(record.reason) === record ? (
                        <button
                          type="button"
                          className="compare-reason"
                          title="Find codes with this reason"
                          aria-label={`Find codes with reason ${record.reason}`}
                          onClick={() => openSearch({ query: `reason:${record.reason}`, picks: ids })}
                        >
                          {record.reason}
                        </button>
                      ) : (
                        <code>{record[key]}</code>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
              <tr>
                <th scope="row">Sources</th>
                {records.map((record, i) => (
                  <td key={record.id} data-record={`${labels[i]} · ${record.code}`}>
                    <ul className="compare-sources">
                      {record.sources.map(({ url, checkedAt, quote }, n) => (
                        <li key={n}>
                          <blockquote>{quote}</blockquote>
                          <ExternalLink href={url}>{new URL(url).hostname}</ExternalLink>
                          {" · "}
                          <time dateTime={checkedAt}>{checkedAt}</time>
                        </li>
                      ))}
                    </ul>
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      {copyStatus}
    </>
  );
}
