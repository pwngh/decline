import type { CallSetup, FunctionReturns, Prose, ReturnExample, Sample } from "../returns/types.ts";
import { to } from "../site.ts";
import { Code } from "./code.tsx";
import { Inline } from "./inline.tsx";
import { JsonView } from "./json-view.tsx";
import { LanguageTabs } from "./language-tabs.tsx";
import { RadioTabs } from "./radio-tabs.tsx";
import { Table } from "./table.tsx";

/** Prose whose links lead to parts of the API Reference: on that page by fragment, elsewhere by address. */
function Text({ prose, reference }: { prose: Prose; reference: boolean }) {
  return prose.map((part, i) =>
    typeof part === "string" ? (
      <Inline key={i} text={part} />
    ) : (
      <a key={i} href={reference ? `#${part.anchor}` : to(`reference/#${part.anchor}`)}>
        {part.text}
      </a>
    ),
  );
}

/** What a function returns: the heading, the fields its table lists, and what they share with another function's. */
export function ReturnedFields({ returns, reference = true }: { returns: FunctionReturns; reference?: boolean }) {
  const { name, anchor, rows, intro } = returns;
  return (
    <div className="returns">
      <h4 id={reference ? `${anchor}-returns` : undefined}>Returns</h4>
      {intro && (
        <p className="returns-intro">
          <Text prose={intro} reference={reference} />
        </p>
      )}
      <Table label={`${name}() returned fields`} columns={["Field", "Type", "Meaning"]} rows={rows} />
    </div>
  );
}

/** A function's examples, and the notes on what they leave out and where their data came from. */
export function ReturnedExamples({
  returns,
  setup,
  reference = true,
}: {
  returns: FunctionReturns;
  setup: CallSetup;
  reference?: boolean;
}) {
  return (
    <div className="returns">
      <Examples returns={returns} setup={setup} />
      {returns.notes.map((note, i) => (
        <p key={i} className="returns-note">
          <Text prose={note} reference={reference} />
        </p>
      ))}
    </div>
  );
}

/** One language's call: its install line, the call, and over HTTP the route with each status it answers. */
function CallPanel({ sample, name, setup }: { sample: Sample; name: string; setup: CallSetup }) {
  const install = setup.install[sample.choice];
  return (
    <>
      {install && <Code {...install} />}
      {sample.choice === "MCP" && (
        <RadioTabs
          name={`${name}-client`}
          label="MCP client"
          tabs={setup.clients.map(({ client, block }) => ({ title: client, panel: <Code {...block} /> }))}
        />
      )}
      {sample.route && (
        <p className="route">
          <span className="method">{sample.route.method}</span> <code>{sample.route.path}</code>
        </p>
      )}
      <Code {...sample.code} lines />
      {sample.route && (
        <p className="call-note">
          Start the local API first, as <a href={to("install/#local-api")}>Install</a> shows.
        </p>
      )}
      {sample.statuses && (
        <RadioTabs
          name={`${name}-status`}
          label="HTTP status"
          className="status-tabs"
          tabs={sample.statuses.map((status) => ({
            title: status.title,
            label: (
              <>
                <span className={status.ok ? "status-dot ok" : "status-dot fail"} aria-hidden="true" />
                {status.title}
              </>
            ),
            panel: (
              <>
                {status.note && <p className="call-note">{status.note}</p>}
                {status.block && <JsonView block={status.block} />}
              </>
            ),
          }))}
        />
      )}
    </>
  );
}

/**
 * One example: what it shows, the call in each language it has, and what that language prints. Picking a
 * language swaps the call and its result together, without scripts too.
 */
function Example({ example, name, setup }: { example: ReturnExample; name: string; setup: CallSetup }) {
  return (
    <div className="example">
      <p className="example-about">
        <Inline text={example.about} />
      </p>
      <p className="example-input">
        Call <code>{example.input}</code>
      </p>
      <LanguageTabs
        name={`${name}-call`}
        samples={example.samples.map((sample) => ({
          choice: sample.choice,
          panel: <CallPanel sample={sample} name={`${name}-${sample.choice.toLowerCase()}`} setup={setup} />,
        }))}
      />
      {example.results.map(({ for: languages, block }) => (
        <div key={block.label} className="example-result" data-for={languages.join(" ")}>
          <JsonView block={block} />
        </div>
      ))}
    </div>
  );
}

/** A function's examples. Several open from a menu of named cases, and each case swaps its call and result. */
export function Examples({ returns, setup }: { returns: FunctionReturns; setup: CallSetup }) {
  const { name, anchor, examples } = returns;
  if (examples.length === 1) return <Example example={examples[0]!} name={`${anchor}-example`} setup={setup} />;
  return (
    <RadioTabs
      name={`${anchor}-examples`}
      label={`${name}() examples`}
      className="example-tabs"
      tabs={examples.map((example, i) => ({
        title: example.tab,
        panel: <Example example={example} name={`${anchor}-example-${i}`} setup={setup} />,
      }))}
    />
  );
}
