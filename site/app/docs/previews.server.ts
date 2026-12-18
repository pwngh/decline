// What the variables in the docs samples hold. The field names come from the published schemas.
import decisionSchema from "../../../contracts/decision.schema.json";
import entrySchema from "../../../contracts/entry.schema.json";
import { withShapes } from "../returns/returns.server.ts";
import { hold, holdFixture } from "./results.server.ts";

/** A paragraph, a heading, or terms with their meanings. `Backticks` mark code. */
export type Block = string | { heading: string } | [term: string, meaning: string][];

interface Spec {
  type?: string;
  enum?: unknown[];
  const?: string | object;
  $ref?: string;
  items?: Spec;
  required?: string[];
  properties?: Record<string, Spec>;
}

const entry = entrySchema as Spec;
const definitions = entrySchema.$defs as Record<string, Spec>;
const decision = decisionSchema.$defs.Decision as Spec;

// Each {{shape:<id>}} is a result from site/app/returns/examples.json.
const UNAVAILABLE = "{{shape:decision-unavailable}}";
const ALTERNATIVES = withShapes(
  "An unmapped code returns its `code`, as in {{shape:lookup-unknown}}. Invalid input returns {{shape:invalid-input}}.",
);
const UNDEFINED = "On an inspection error, destructuring this field gives `undefined`.";
const NO_DECISION = "If the outer decision returns an error, this variable is `undefined`.";

function list(names: string[]) {
  return names.map((name) => `\`${name}\``).join(", ");
}

/** A matched entry's fields by type. Objects and arrays list their own members. */
function matchedFields(): Block[] {
  const required = new Set(entry.required);
  const strings: string[] = [];
  const optional: string[] = [];
  const integers: string[] = [];
  const structured: [string, string][] = [];
  for (const [name, spec] of Object.entries(entry.properties!)) {
    if (spec.type === "object" || spec.type === "array") {
      const reference = spec.items?.$ref?.split("/").at(-1);
      const item = reference ? definitions[reference]! : (spec.items ?? spec);
      const members = Object.keys(item.properties!).map((key) =>
        item.required!.includes(key) ? key : `${key}?`,
      );
      const label = name + (required.has(name) ? "" : "?") + (spec.type === "array" ? "[]" : "");
      structured.push([`\`${label}\``, list(members)]);
    } else if (spec.enum?.every(Number.isInteger)) {
      integers.push(name);
    } else {
      (required.has(name) ? strings : optional).push(name);
    }
  }
  return [
    { heading: "Matched entry" },
    [
      ["Required strings", list([...strings, "dataVersion"])],
      ["Optional strings", list(optional)],
      ["Optional integers", list(integers)],
      ...structured,
    ],
    "Brackets indicate an array. A question mark marks an optional field.",
  ];
}

/** JSON on one line, with a space after each colon and comma. */
function inline(value: unknown) {
  return JSON.stringify(value, null, 1)
    .replace(/(?<=[[{])\n\s*|\n\s*(?=[\]}])/g, "")
    .replace(/\n\s*/g, " ");
}

/** The fields and values of one sample object. */
function sampleFields(value: object): Block {
  return Object.entries(value).map(([name, field]) => [
    `\`${name}\``,
    field !== null && typeof field === "object" && !Array.isArray(field)
      ? list(Object.entries(field).map(([key, item]) => `${key}: ${inline(item)}`))
      : `\`${inline(field)}\``,
  ]);
}

const MATCHED = matchedFields();
const SIGNALS: Block[] = [
  { heading: "Each signal" },
  [
    ["`field`", "Catalog field path for this signal."],
    ["`index` (optional)", "Zero-based position in the source list."],
    ["`result`", "Matched entry below, an unmapped code or an input error."],
  ],
  withShapes(
    "For an unmapped code, the signal’s result keeps the `code`, as in {{shape:signal-unknown}}. For an invalid code, its result is {{shape:signal-invalid}}.",
  ),
  ...MATCHED,
];
const INSPECTION: Block = [
  ["`processor`, `api`, `operation`", "Names identifying the inspected response."],
  ["`primary`", "Matched entry below, or `null` when the outcome is unresolved."],
  ["`signals`", "Array of field results in inspection order. May be empty."],
];
const INSPECTION_ERRORS = withShapes(
  "Invalid input returns {{shape:invalid-input}}. If the processor requires an operation and it is omitted, the result lists the available operations, as in {{shape:operation-required}} for Authorize.net.",
);
const DECISION: Block[] = [
  `A matched decision contains ${list(decision.required!)}. Optional fields are ${list(
    Object.keys(decision.properties!).filter((name) => !decision.required!.includes(name)),
  )}.`,
  [
    ["`sources[]`", list(Object.keys(definitions.source!.properties!))],
    ["`tested` (optional)", list(Object.keys(entry.properties!.tested!.properties!))],
    ["`wouldChangeWith[]`", list(Object.keys(decision.properties!.wouldChangeWith!.items!.const!))],
  ],
];

export const PREVIEWS = {
  inspection: {
    title: "Inspection report",
    blocks: [INSPECTION, INSPECTION_ERRORS, ...SIGNALS],
  },
  batch: {
    title: "Batch results",
    blocks: [
      "Each item contains an inspection report or an input error in the same order as the request.",
      INSPECTION,
      INSPECTION_ERRORS,
      ...SIGNALS,
    ],
  },
  detection: {
    title: "Operation detection",
    blocks: [
      [
        ["`detectedOperation`", "Qualified operation name when exactly one operation matches."],
        ["`ambiguous_operation`", "The candidates array lists all matching operations."],
        ["`unrecognized_operation`", "No operation matched the response shape."],
      ],
      INSPECTION,
      ...SIGNALS,
    ],
  },
  "decision-report": {
    title: "Inspection inside the decision",
    blocks: [INSPECTION, NO_DECISION, ...SIGNALS],
  },
  "field-decision": {
    title: "Field decision",
    blocks: [
      ...DECISION,
      withShapes(
        `An unmapped code returns {{shape:decide-unknown}}. Invalid input adds an \`issue\` that identifies the problem with the field request, as in {{shape:issue-field-required}}. An unsupported rule returns ${UNAVAILABLE}.`,
      ),
    ],
  },
  "primary-decision": {
    title: "Decision for the primary field",
    blocks: [
      ...DECISION,
      withShapes(`An unresolved primary gives \`null\`. An unsupported rule returns ${UNAVAILABLE}.`),
      NO_DECISION,
    ],
  },
  "optional-inspection": {
    title: "Inspection report or null",
    blocks: [
      "The example sets this variable to `null` when it skips inspection.",
      INSPECTION,
      INSPECTION_ERRORS,
      ...SIGNALS,
    ],
  },
  primary: {
    title: "Primary result",
    blocks: ["A matched entry, or `null` when no primary result was resolved.", UNDEFINED, ...MATCHED],
  },
  signals: {
    title: "Inspection signals",
    blocks: [
      "An array with one item for each reported field occurrence. The array can be empty.",
      UNDEFINED,
      ...SIGNALS,
    ],
  },
  lookup: {
    title: "Lookup result",
    blocks: [ALTERNATIVES, ...MATCHED],
  },
  "optional-provider": {
    title: "Failure lookup or None",
    blocks: [
      "The example keeps `None` until it retrieves a failure resource.",
      ALTERNATIVES,
      ...MATCHED,
    ],
  },
  "merchant-advice": {
    title: "Observed merchant advice",
    blocks: [
      "The result for the transaction’s `merchantAdviceCode`, or `null` when the inspection has no advice signal.",
      ALTERNATIVES,
      ...MATCHED,
    ],
  },
  "advice-target": {
    title: "Scope of the advice",
    blocks: [
      "A payment or recurring agreement identified by this example, or `null` when no target was established.",
      [
        ["`transactionId`", "ID of the declined Braintree sale for advice 03."],
        ["`agreementId`", "App-owned agreement ID for advice 21."],
      ],
    ],
  },
  "hold-payment": {
    title: "Matched payment",
    blocks: ["The lookup returns these fields for this hold.", sampleFields(hold)],
  },
  hold: {
    title: "Merchant test vector",
    blocks: [
      "These are the values in the pinned hold fixture. If the ID is absent, `find()` returns `undefined`.",
      sampleFields(holdFixture),
    ],
  },
} satisfies Record<string, { title: string; blocks: Block[] }>;
