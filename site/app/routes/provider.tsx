import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import examples from "../../../examples/providers.json";
import siteLinks from "../../../scripts/site_links.json";
import { dataVersion, providerApis } from "../catalog.server.ts";
import { Breakable, CodeTable } from "../components/code-table.tsx";
import { useCopy } from "../components/copy.tsx";
import { OfficialLinks } from "../components/official-links.tsx";
import { PageHeader } from "../components/page-header.tsx";
import { ADDED_IN, PROVIDERS } from "../content/catalog.ts";
import { filterRows } from "../filter.ts";
import { pageMeta, to } from "../site.ts";
import type { Route } from "./+types/provider";

export function loader({ params }: Route.LoaderArgs) {
  const provider = PROVIDERS.find(({ slug }) => slug === params.slug);
  if (!provider) throw new Response(null, { status: 404 });
  return {
    provider,
    apis: providerApis(provider),
    example: (examples as Record<string, string>)[provider.id],
    links: (siteLinks.providers as Record<string, string[][]>)[provider.id],
    version: dataVersion,
  };
}

export function meta({ loaderData: { provider } }: Route.MetaArgs) {
  return pageMeta(
    provider.name,
    `Look up ${provider.name} response codes by API and field, with a suggested next step and dated sources.`,
    `providers/${provider.slug}/`,
  );
}

function count(n: number, noun: string) {
  return `${n.toLocaleString("en-US")} ${noun}${n === 1 ? "" : "s"}`;
}

function Resources({ apis, example, links }: Pick<Route.ComponentProps["loaderData"], "apis" | "example" | "links">) {
  if (apis.length < 2 && !example && !links) return null;
  const language = { js: "JavaScript", php: "PHP", python: "Python" }[example?.split("/")[0] ?? ""];
  return (
    <details className="resources">
      <summary>Developer resources</summary>
      {apis.length > 1 && (
        <p className="official-links">
          APIs
          {apis.map(({ api, anchor }) => (
            <Fragment key={anchor}>
              {" "}
              <a href={`#${anchor}`}>{api}</a>
            </Fragment>
          ))}
        </p>
      )}
      {example && <a href={to(`examples/source/${example}.txt`)}>{`${language} example`}</a>}
      <OfficialLinks links={links} />
    </details>
  );
}

export default function ProviderPage({ loaderData }: Route.ComponentProps) {
  const { provider, apis, example, links, version } = loaderData;
  const sections = useMemo(() => apis.flatMap((group) => group.sections), [apis]);
  const [query, setQuery] = useState("");
  const [anchor, setAnchor] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const select = useRef<HTMLSelectElement>(null);
  const [copy, copyStatus] = useCopy();
  const filter = useMemo(() => filterRows(sections, query, anchor), [sections, query, anchor]);

  function showAll() {
    setQuery("");
    setAnchor("");
  }

  function clear() {
    showAll();
    input.current!.focus();
  }

  // Someone may type, or the browser may restore a choice, before the scripts arrive.
  useEffect(() => {
    setQuery(input.current!.value);
    setAnchor(select.current?.value ?? "");
  }, []);

  // A link to a row the filter has hidden shows every row again, then goes to it.
  useEffect(() => {
    function reveal() {
      const target = document.querySelector(":target");
      if (!target?.closest("[hidden]")) return;
      flushSync(showAll);
      target.scrollIntoView();
    }
    addEventListener("hashchange", reveal);
    // Search sends this when it opens the row already in the address, which fires no hashchange.
    document.addEventListener("reveal-row", reveal);
    return () => {
      removeEventListener("hashchange", reveal);
      document.removeEventListener("reveal-row", reveal);
    };
  }, []);

  return (
    <div className="catalog-page">
      <PageHeader section="Providers &amp; Standards" title={provider.name} />
      <p className="catalog-meta">
        {`${count(
          sections.reduce((sum, { rows }) => sum + rows.length, 0),
          "code",
        )} · ${count(sections.length, "response field")}`}
      </p>
      <div
        id="filter"
        onKeyDown={(event) => {
          if (event.key !== "Escape" || !filter) return;
          event.preventDefault();
          clear();
        }}
      >
        <label>
          <input
            ref={input}
            type="search"
            placeholder="Filter codes or meanings"
            aria-label="Filter codes or meanings"
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        {sections.length > 1 && (
          <select
            ref={select}
            aria-label="Response field"
            value={anchor}
            onChange={(event) => setAnchor(event.target.value)}
          >
            <option value="">All fields</option>
            {sections.map((section) => (
              <option key={section.anchor} value={section.anchor}>
                {`${section.api} / ${section.field}`}
              </option>
            ))}
          </select>
        )}
        {filter && (
          <button type="button" onClick={clear}>
            Reset
          </button>
        )}
      </div>
      <p className="matches" role="status">
        {filter?.status}
      </p>
      <Resources apis={apis} example={example} links={links} />
      {apis.map((group) => (
        <section
          key={group.anchor}
          className="field-group"
          id={group.anchor}
          hidden={group.sections.every((section) => filter?.visible.get(section.anchor)!.size === 0)}
        >
          <h2>{`API · ${group.api}`}</h2>
          {group.sections.map((section) => {
            const visible = filter?.visible.get(section.anchor);
            return (
              <div key={section.anchor} hidden={visible?.size === 0}>
                <h3 id={section.anchor}>
                  <code>
                    <Breakable text={section.field} after="." />
                  </code>
                  <span>{(visible?.size ?? section.rows.length).toLocaleString("en-US")}</span>
                </h3>
                {ADDED_IN[`${provider.id}|${section.api}|${section.field}`] && (
                  <p className="since">
                    {`This advice requires decline ${ADDED_IN[`${provider.id}|${section.api}|${section.field}`]} or later. Check the installed dataVersion.`}
                  </p>
                )}
                <CodeTable
                  provider={provider}
                  section={section}
                  label={`${section.api} / ${section.field}`}
                  version={version}
                  visible={visible}
                  onCopy={copy}
                />
              </div>
            );
          })}
        </section>
      ))}
      {copyStatus}
    </div>
  );
}
