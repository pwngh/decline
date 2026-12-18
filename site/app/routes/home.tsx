import { Fragment, type ReactNode } from "react";
import { Code } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { Footer } from "../components/footer.tsx";
import { Inspector } from "../components/inspector.tsx";
import { Mast } from "../components/mast.tsx";
import { openSearch } from "../components/search.tsx";
import { label } from "../content/catalog.ts";
import { ACTIONS } from "../content/meanings.ts";
import { COVERAGE, EXAMPLES, INSTALL, PAIRS, STATUS, type Side } from "../home/home.server.ts";
import { pageMeta, to } from "../site.ts";
import "../styles/home.css";
import type { Route } from "./+types/home";

export function loader() {
  return { examples: EXAMPLES, pairs: PAIRS, install: INSTALL, coverage: COVERAGE, status: STATUS };
}

export function meta() {
  return pageMeta(
    "Tell a hold from a decline",
    "Debug payment failures locally. Look up an exact code or inspect a redacted gateway response for cited next steps.",
    "",
  );
}

/** Tabs made of radio buttons, so each panel opens without scripts. */
function RadioTabs({ name, label: groupLabel, tabs }: { name: string; label: string; tabs: { title: string; panel: ReactNode }[] }) {
  return (
    <div className="radio-tabs" role="group" aria-label={groupLabel}>
      {tabs.map(({ title, panel }, i) => (
        <Fragment key={title}>
          <input type="radio" id={`${name}-${i}`} name={name} defaultChecked={i === 0} aria-controls={`${name}-panel-${i}`} />
          <label htmlFor={`${name}-${i}`}>{title}</label>
          <div className="radio-panel" id={`${name}-panel-${i}`}>
            {panel}
          </div>
        </Fragment>
      ))}
    </div>
  );
}

const STEPS: Partial<Record<string, string>> = {
  check_status_first: "Check status first",
  stop_recurring: "Stop affected recurring payments",
  stop: "Stop this attempt",
  treat_as_dispute: "Treat as a dispute",
};

function SideCard({ side: { entry, provider, slug, id, api, field, code } }: { side: Side }) {
  const warning = entry.baseAction === "stop" || entry.baseAction === "stop_recurring" || entry.cardStatus === "retire";
  let step = STEPS[entry.baseAction] ?? ACTIONS[entry.baseAction];
  if (entry.cardStatus === "retire") step += " · Retire the card";
  if (entry.cardStatus === "reverify") step += " · Verify the card again";
  return (
    <article>
      <h3>
        <a href={`${to(`providers/${slug}/`)}#${id}`}>
          {provider}
          <code>{code}</code>
        </a>
      </h3>
      <code>{field}</code>
      <p className={warning ? "pair-warning" : undefined}>{step}</p>
      <div>{entry.processorText}</div>
      <details>
        <summary>Details</summary>
        <code>{`${api} / ${field}`}</code>
        <code>
          <strong>{`${label(entry.reason)} · ${entry.baseAction}`}</strong>
        </code>
        {/* An unknown card status says nothing, so only a known one is listed. */}
        {(entry.cardStatus !== "unknown" || entry.processorDeclineType) && (
          <code>
            {[
              entry.cardStatus !== "unknown" && `cardStatus ${entry.cardStatus}`,
              entry.processorDeclineType && `processorDeclineType ${entry.processorDeclineType}`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </code>
        )}
        {entry.sources.map(({ url, quote }, i) => (
          // One page can back an entry with more than one quote.
          <blockquote key={i}>
            <q>{quote}</q> <ExternalLink href={url}>{new URL(url).hostname}</ExternalLink>
          </blockquote>
        ))}
      </details>
    </article>
  );
}

export default function Home({ loaderData: { examples, pairs, install, coverage, status } }: Route.ComponentProps) {
  const providers = coverage.flatMap(({ providers: members }) => members);
  return (
    <div className="home">
      <Mast version={status.version} />
      <main id="content" className="wrap">
        <div className="hero">
          <h1 id="page-heading">Tell a hold from a decline</h1>
          <p>{`${status.codes.toLocaleString("en-US")} payment codes. Cited next steps. Runs locally.`}</p>
        </div>
        <Inspector examples={examples} decorated level={2} onSearch={(query, from) => openSearch({ query, picks: [] }, from)} />

        <section id="compare" aria-labelledby="compare-heading">
          <h2 id="compare-heading">Side by side</h2>
          <RadioTabs
            name="outcome"
            label="Compare by outcome"
            tabs={pairs.map(({ title, sides }) => ({
              title,
              panel: (
                <>
                  <div className="pair">
                    {sides.map((side) => (
                      <SideCard key={side.id} side={side} />
                    ))}
                  </div>
                  <a className="more" href={`${to("compare/")}?${new URLSearchParams(sides.map(({ id }) => ["compare", id]))}`}>
                    Compare full entries →
                  </a>
                </>
              ),
            }))}
          />
        </section>

        <section id="install" aria-labelledby="install-heading">
          <h2 id="install-heading">Install</h2>
          <p className="status">
            Catalog <code>{status.version}</code> · {status.codes.toLocaleString("en-US")} codes · {status.providers} processors and
            standards · <a href={to("reference/")}>API reference</a>
          </p>
          <RadioTabs
            name="client"
            label="Client"
            tabs={install.map(({ name, install: command, example, prints }) => ({
              title: name,
              panel: (
                <>
                  {command && <Code {...command} />}
                  <Code {...example} />
                  {prints && (
                    <p className="prints">
                      Prints <code>{prints}</code>
                    </p>
                  )}
                </>
              ),
            }))}
          />
          <p className="registries">
            Published packages · <ExternalLink href="https://www.npmjs.com/package/@pwngh/decline">npm</ExternalLink> ·{" "}
            <ExternalLink href="https://pypi.org/project/decline/">PyPI</ExternalLink> ·{" "}
            <ExternalLink href="https://packagist.org/packages/pwngh/decline">Packagist</ExternalLink>
          </p>
          <h3>{`${providers.length} processors and standards`}</h3>
          <ul className="coverage">
            {providers.map(({ id, name, slug }) => (
              <li key={id}>
                <a href={to(`providers/${slug}/`)}>{name}</a>
              </li>
            ))}
          </ul>
          <p>
            <a className="more" href={to("install/")}>
              Offline installs, the command line, MCP and the HTTP API →
            </a>
          </p>
        </section>
        <Footer version={status.version} />
      </main>
    </div>
  );
}
