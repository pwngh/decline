import type { KeyboardEvent } from "react";
import operations from "../../../clients/operations.json";
import { Code } from "../components/code.tsx";
import { Inline } from "../components/inline.tsx";
import { PageHeader } from "../components/page-header.tsx";
import { Examples } from "../components/returns.tsx";
import { Preview } from "../components/preview.tsx";
import { Table } from "../components/table.tsx";
import {
  ACTIONS,
  AUDIENCES,
  CARD_STATUSES,
  DECLINE_TYPES,
  ERROR_KINDS,
  REASONS,
} from "../content/meanings.ts";
import { CALLS, ERRORS, FIELDS, ISSUES } from "../content/reference.ts";
import { highlight } from "../highlight.server.ts";
import { CALL_SETUP, RETURNS } from "../returns/returns.server.ts";
import { pageMeta } from "../site.ts";
import type { Route } from "./+types/reference";

const FORMATS = {
  json: "Parsed response object or JSON object text",
  elavon: "Converge XML text with a `txn` root",
  heartland: "Portico SOAP XML text or parsed Portico response object",
  form: "URL-encoded Direct Post text or parsed response",
  nacha: "Parsed `{returnCode}` object or a 94-character type 7, addenda 99 record",
  iso: "Decoded ISO 8583 response object or its JSON text",
};

interface Operation {
  processor: string;
  primary?: string[];
  extra?: string[];
  format?: keyof typeof FORMATS;
}

/** One provider helper as a table row. The status helper takes a lookup key instead of a response. */
function operationRow([helper, { processor, primary, extra, format = "json" }]: [string, Operation]) {
  const python = helper.replace(/([a-z])([A-Z])/g, "$1_$2").toLowerCase();
  const status = helper === "authorizeNet.status";
  const fields = (names: string[] = []) => names.map((name) => `\`${name}\``).join(" · ");
  return [
    helper,
    `\`${python}\``,
    `\`${processor}\``,
    status ? "Direct lookup" : helper.split(".")[1]!,
    status ? "`{code: string}`, returns `LookupResult`" : FORMATS[format],
    status ? "Fixed lookup field" : fields(primary),
    fields(extra) || "None",
  ];
}

/** A value in a table, with the JSON it appears in. */
interface Value {
  name: string;
  cells: string[];
  about: string;
  example: object;
}

function enumValues(field: string, meanings: Record<string, string>): Value[] {
  return Object.entries(meanings).map(([name, meaning]) => ({
    name,
    cells: [meaning],
    about: meaning,
    example: { [field]: name },
  }));
}

export function loader() {
  const rows = Object.entries(operations as Record<string, Operation>);
  return {
    calls: CALLS.map(({ signatures, ...call }) => ({
      ...call,
      signatures: [
        { label: "JavaScript signature", html: highlight(signatures.JavaScript, "typescript") },
        { label: "Python signature", html: highlight(signatures.Python, "python") },
        { label: "PHP signature", html: highlight(signatures.PHP, "php") },
      ],
    })),
    fields: FIELDS,
    returns: RETURNS,
    setup: CALL_SETUP,
    providers: new Set(rows.map(([, { processor }]) => processor)).size,
    operations: rows.map(operationRow),
    reasons: enumValues("reason", REASONS),
    enums: [
      {
        title: "baseAction / action",
        field: "baseAction",
        values: enumValues("baseAction", ACTIONS).map((value) => ({
          ...value,
          about: `${value.about} Decision responses use the same value in \`action\`.`,
        })),
      },
      { title: "cardStatus", field: "cardStatus", values: enumValues("cardStatus", CARD_STATUSES) },
      { title: "errorKind", field: "errorKind", values: enumValues("errorKind", ERROR_KINDS) },
      { title: "audience", field: "audience", values: enumValues("audience", AUDIENCES) },
      {
        title: "processorDeclineType",
        field: "processorDeclineType",
        values: enumValues("processorDeclineType", DECLINE_TYPES),
      },
    ],
    errors: Object.entries(ERRORS).map(([name, { trigger, fields, example }]) => ({
      name,
      cells: [trigger, fields],
      about: `${trigger} ${fields}`,
      example: { error: name, ...example },
    })),
    issues: Object.entries(ISSUES).map(([name, meaning]) => ({
      name,
      cells: [meaning],
      about: meaning,
      example: { error: "invalid_input", issue: name },
    })),
  };
}

export function meta() {
  return pageMeta(
    "API Reference",
    "SDK signatures, parameters, outputs, enums and deterministic errors.",
    "reference/",
  );
}

interface ValuesProps {
  kind: string;
  label: string;
  columns: string[];
  values: Value[];
}

/** A table whose first column opens each value's JSON. */
function Values({ kind, label, columns, values }: ValuesProps) {
  const rows = values.map(({ name, cells }) => [name, ...cells]);
  return (
    <>
      <Table label={label} columns={columns} rows={rows} preview={kind} />
      {values.map(({ name, about, example }) => (
        <Preview key={name} id={`${kind}-${name}`} title={<code>{name}</code>}>
          <p>
            <Inline text={about} />
          </p>
          <pre>
            <code>{JSON.stringify(example, null, 2)}</code>
          </pre>
        </Preview>
      ))}
    </>
  );
}

/** With a value's preview open, the arrow keys open the next or previous one. */
function stepThroughValues(event: KeyboardEvent<HTMLElement>) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  const button = event.target as HTMLButtonElement;
  if (!step || !button.popoverTargetElement?.matches(":popover-open")) return;
  event.preventDefault();
  const buttons = [...event.currentTarget.querySelectorAll<HTMLButtonElement>(".explained")].filter((each) =>
    each.checkVisibility(),
  );
  const next = buttons[buttons.indexOf(button) + step];
  next?.focus();
  next?.click();
}

const PARAMETER_COLUMNS = ["Parameter", "Type", "Required / Default", "Allowed Values", "Short Explanation"];
const OPERATION_COLUMNS = [
  "Helper",
  "Python helper",
  "Processor",
  "Operation",
  "Response input",
  "Primary fields",
  "Additional fields",
];

export default function Reference({ loaderData }: Route.ComponentProps) {
  const { calls, providers, operations, fields, returns, setup, reasons, enums, errors, issues } = loaderData;
  return (
    <div className="reference-page" onKeyDown={stepThroughValues}>
      <PageHeader section="Getting Started" title="API Reference" />
      <p className="lead">
        Look up a payment code or inspect a gateway response. The SDK returns a normalized result with the
        sources that support it.
      </p>
      <div className="contract-overview" role="group" aria-labelledby="contract-anatomy">
        <p id="contract-anatomy">Contract Anatomy</p>
        <ol>
          <li>
            <strong>Raw Response / Code</strong>
            <span>Read the operation or exact field.</span>
          </li>
          <li>
            <strong>Normalized Decision</strong>
            <span>Resolve the outcome and next step.</span>
          </li>
          <li>
            <strong>Cited Source</strong>
            <span>Trace the result to its published evidence.</span>
          </li>
        </ol>
      </div>
      <nav className="reference-links profile-links" aria-label="On this page">
        <ul>
          <li>
            <a href="#calls">Public calls</a>
          </li>
          <li>
            <a href="#outputs">Returned fields</a>
          </li>
          <li>
            <a href="#enums">Enum values</a>
          </li>
          <li>
            <a href="#errors">Error shapes</a>
          </li>
          <li>
            <a href="#provider-operations">Provider operations</a>
          </li>
        </ul>
      </nav>
      <section>
        <h2 id="calls">Public Calls &amp; Parameters</h2>
        <p>
          Import named functions and <code>decline</code> from <code>@pwngh/decline</code> in JavaScript. In
          Python, use <code>import decline</code> for module functions or{" "}
          <code>from decline import decline</code> for provider helpers. After loading Composer’s
          autoloader, call PHP functions in the <code>\Decline\</code> namespace.
        </p>
        <p>
          Set <code>DECLINE_CATALOG_SHA256</code> (64 hexadecimal characters) or{" "}
          <code>DECLINE_CATALOG_SHA384</code> (96 hexadecimal characters) to pin the installed catalog
          bytes. Every supplied pin must match.
        </p>
        <p>
          Lookup and field-decision identifiers and codes are nonempty strings of at most 128 characters.
        </p>
        {calls.map(({ name, anchor, alias, summary, signatures, parameters }) => (
          <div key={name}>
            <h3 id={anchor}>
              <code id={alias}>{name}</code>
            </h3>
            <p>{summary}</p>
            <div className="example-grid signatures">
              {signatures.map((signature) => (
                <Code key={signature.label} {...signature} />
              ))}
            </div>
            <Table label={`${name} parameters and options`} columns={PARAMETER_COLUMNS} rows={parameters} />
            {name === "decide" && (
              <p>
                Field decisions accept <code>avs</code> as context. Extra keys such as <code>cvv</code>,{" "}
                <code>cavv</code>, <code>attempt</code> and <code>recurring</code> return{" "}
                <code>invalid_input</code>. Response decisions take context from the response.
              </p>
            )}
            {name === "decide" && (
              <div className="returns">
                <Examples returns={returns.decide} setup={setup} />
              </div>
            )}
          </div>
        ))}
        <details className="provider-routing">
          <summary>
            Provider routing <span>{`${providers} providers · ${operations.length} operations`}</span>
          </summary>
          <p>
            JavaScript and PHP share the helper names below. Python uses the corresponding snake-case
            names. In inspection requests, use the Operation column in all three languages. The default
            field selection can depend on the response shape. The status helper is also available as{" "}
            <code>{"decline.authorizeNet.status({code})"}</code>,{" "}
            <code>decline.authorize_net.status(body)</code> and{" "}
            <code>{"\\Decline\\decline()->authorizeNet->status($body)"}</code>.
          </p>
          <Table
            label="Provider operations and allowed fields"
            columns={OPERATION_COLUMNS}
            rows={operations}
          />
        </details>
      </section>
      <section>
        <h2 id="outputs">Output Fields, Enums &amp; Error Shapes</h2>
        <h3>Returned fields</h3>
        <p>
          A matched lookup returns the hydrated catalog entry plus <code>dataVersion</code>. An unmapped
          offline lookup returns <code>{'{reason: "unknown", code, dataVersion}'}</code>. HTTP, CLI, MCP and
          field decisions return <code>{'{reason: "unknown", dataVersion}'}</code> for unmapped codes.
          Inspection signals retain their field and any item index.
        </p>
        <Table label="Returned fields" columns={["Field", "Type", "Meaning"]} rows={fields} />
        <h3 id="enums">Enum values</h3>
        <p className="step-help">
          Select a value or error to see its JSON and rule. Use <kbd>↑</kbd> and <kbd>↓</kbd> to move
          between items or <kbd>Esc</kbd> to close.
        </p>
        <details>
          <summary>
            <code>reason</code> <span>{reasons.length} values</span>
          </summary>
          <Values kind="reason" label="reason" columns={["Value", "Meaning"]} values={reasons} />
        </details>
        {enums.map(({ title, field, values }) => (
          <div key={field}>
            <h4>
              <code>{title}</code>
            </h4>
            <Values kind={field} label={title} columns={["Value", "Meaning"]} values={values} />
          </div>
        ))}
        <h3 id="errors">Deterministic error shapes</h3>
        <p>
          The value of <code>error</code> is the literal shown in the first column.
        </p>
        <Values kind="error" label="Error shapes" columns={["Error", "Trigger", "Fields"]} values={errors} />
        <h4>
          <code>invalid_input.issue</code>
        </h4>
        <Values
          kind="issue"
          label="Decision validation issues"
          columns={["Value", "Meaning"]}
          values={issues}
        />
      </section>
    </div>
  );
}
