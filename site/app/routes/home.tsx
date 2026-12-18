import { useEffect, useState } from "react";
import { Code } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { Footer } from "../components/footer.tsx";
import { Inspector } from "../components/inspector.tsx";
import { LanguageTabs } from "../components/language-tabs.tsx";
import { Mast } from "../components/mast.tsx";
import { RadioTabs } from "../components/radio-tabs.tsx";
import { inspectTarget, openSearch } from "../components/search.tsx";
import { label } from "../content/catalog.ts";
import { ACTIONS } from "../content/meanings.ts";
import { COVERAGE, EXAMPLES, INSTALL, MATCHED, PAIRS, STATUS, type Side } from "../home/home.server.ts";
import { Barcode, seedOf } from "../inspect/barcode.tsx";
import { pageMeta, to } from "../site.ts";
import "../styles/home.css";
import type { Route } from "./+types/home";

const LOCAL = ["CLI", "MCP"] as const;

/**
 * A receipt's link in the address, `#receipt=1&…`, for the inspector to read: when the page opens, when the
 * address changes to another link, and again when the page comes back from the back-forward cache, which shows
 * the first example instead of what was on it. The page never writes to the address itself.
 */
function useReceiptLink() {
  const [link, setLink] = useState<{ fragment: string }>();
  useEffect(() => {
    let last: string | undefined;
    const read = () => {
      const fragment = location.hash.slice(1);
      if (fragment.startsWith("receipt=") && fragment !== last) setLink({ fragment: (last = fragment) });
    };
    const forget = () => (last = undefined);
    const show = (event: PageTransitionEvent) => event.persisted && read();
    read();
    addEventListener("hashchange", read);
    addEventListener("pagehide", forget);
    addEventListener("pageshow", show);
    return () => {
      removeEventListener("hashchange", read);
      removeEventListener("pagehide", forget);
      removeEventListener("pageshow", show);
    };
  }, []);
  return link;
}

export function loader() {
  return { examples: EXAMPLES, pairs: PAIRS, matched: MATCHED, install: INSTALL, coverage: COVERAGE, status: STATUS };
}

export function meta() {
  return pageMeta(
    "Tell a hold from a decline",
    "Debug payment failures locally. Look up an exact code or inspect a redacted gateway response for cited next steps.",
    "",
  );
}

const STEPS: Partial<Record<string, string>> = {
  check_status_first: "Check status first",
  stop_recurring: "Stop affected recurring payments",
  stop: "Stop this attempt",
  treat_as_dispute: "Treat as a dispute",
};

/** Opens a pair in Side by side: checks its tab, brings the section into view and focuses the tab. The address stays. */
function showPair(pair: number) {
  const radio = document.getElementById(`outcome-${pair}`) as HTMLInputElement;
  radio.checked = true;
  document.getElementById("compare")!.scrollIntoView();
  radio.focus({ preventScroll: true });
}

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
      {/* Reads the row in the inspector above, as search's Inspect does. */}
      <button type="button" className="script-only" onClick={() => inspectTarget()?.load(id, "pair")}>
        Load in inspector <span aria-hidden="true">↑</span>
      </button>
    </article>
  );
}

export default function Home({ loaderData: { examples, pairs, matched, install, coverage, status } }: Route.ComponentProps) {
  const providers = coverage.flatMap(({ providers: members }) => members);
  // The pair whose codes mean what the receipt says, which follows each new receipt.
  const [pair, setPair] = useState(matched);
  const link = useReceiptLink();
  return (
    <div className="home">
      <Mast version={status.version} />
      <main id="content" className="wrap">
        <div className="hero">
          <h1 id="page-heading">Tell a hold from a decline</h1>
          <p>{`${status.codes.toLocaleString("en-US")} payment codes. Cited next steps. Runs locally.`}</p>
        </div>
        <Inspector
          examples={examples}
          link={link}
          decorated={(view) => <Barcode seed={seedOf(view)} />}
          level={2}
          target
          onSearch={(query, from) => openSearch({ query, picks: [] }, from)}
          onPair={setPair}
          onCompare={showPair}
        />

        <section id="compare" aria-labelledby="compare-heading">
          <h2 id="compare-heading">Side by side</h2>
          <p id="outcome-matched" hidden>
            Matches your receipt
          </p>
          <RadioTabs
            name="outcome"
            label="Compare by outcome"
            matched={pair}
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
          {/* Each run of text is one string, so the page holds no markers between its parts. */}
          <p className="status">
            Catalog <code>{status.version}</code>
            {` · ${status.codes.toLocaleString("en-US")} codes · ${status.providers} processors and standards · `}
            <a href={to("reference/")}>API reference</a>
          </p>
          <LanguageTabs
            name="client"
            label="Client"
            // The command line and the MCP server are this section's own: picking one keeps nothing.
            local={LOCAL}
            samples={install.map(({ name, install: command, example, prints }) => ({
              choice: name,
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
            Published packages · <ExternalLink href="https://www.npmjs.com/package/@pwngh/decline">npm</ExternalLink>
            {" · "}
            <ExternalLink href="https://pypi.org/project/decline/">PyPI</ExternalLink>
            {" · "}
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
