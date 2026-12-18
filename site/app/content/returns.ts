// What each function returns, row by row, for its Returns block. `Backticks` mark code in every cell after the first.
import type { FunctionName } from "../returns/types.ts";

export interface ReturnRow {
  name: string;
  type: string;
  meaning: string;
  /** The keys of the objects this row holds. Its meaning names each one. */
  members?: string[];
}

export const ROWS: Record<FunctionName, ReturnRow[]> = {
  lookup: [
    { name: "processor", type: "string", meaning: "Catalog processor identifier." },
    { name: "api", type: "string", meaning: "Catalog API profile for the response field." },
    { name: "field", type: "string", meaning: "Exact response field path used for the lookup." },
    {
      name: "code",
      type: "string",
      meaning: "Exact code supplied or extracted. Range results echo the requested code.",
    },
    { name: "processorText", type: "string", meaning: "Paraphrase of the processor’s published meaning." },
    { name: "reason", type: "enum", meaning: "Normalized outcome." },
    { name: "errorKind", type: "enum", meaning: "Kind of signal from the processor, gateway, or payment rail." },
    { name: "audience", type: "enum", meaning: "Intended audience for the next step." },
    { name: "cardStatus", type: "enum", meaning: "Instruction for a saved card, if any." },
    {
      name: "baseAction",
      type: "enum",
      meaning: "Action with no additional context. Retry requires an applicable rule and sufficient context.",
    },
    {
      name: "processorDeclineType",
      type: "enum, optional",
      meaning: "Processor’s published hard or soft classification.",
    },
    {
      name: "networkDeclineCategory",
      type: "integer, optional",
      meaning: "Card network’s published reattempt category, 1 to 3.",
    },
    { name: "issuerCode", type: "string, optional", meaning: "Issuer code cited for this entry." },
    {
      name: "effectiveFrom / effectiveTo",
      type: "date string, optional",
      meaning: "Start and end dates of the entry’s effective period.",
    },
    {
      name: "codeRange",
      type: "object, optional",
      meaning:
        "Inclusive bounds for a catalog range of equal-width ASCII decimal codes. `first` and `last` are the lower and upper bounds, including leading zeros.",
      members: ["first", "last"],
    },
    {
      name: "rules[]",
      type: "object array",
      meaning:
        "References to applicable rules for the entry. Each has an `id`, an `effectiveFrom` date and an optional `effectiveTo` date.",
      members: ["id", "effectiveFrom", "effectiveTo"],
    },
    {
      name: "sources[]",
      type: "object array",
      meaning:
        "One or more citations supporting the result. Each has the source `url` (HTTP or HTTPS), the `checkedAt` date and a short `quote` from the cited passage.",
      members: ["url", "checkedAt", "quote"],
    },
    {
      name: "tested",
      type: "object, optional",
      meaning:
        "Recorded sandbox verification. It names the `sandbox` and `endpoint` used and the verification `date`.",
      members: ["sandbox", "endpoint", "date"],
    },
    { name: "dataVersion", type: "string", meaning: "Catalog snapshot used for the lookup or decision." },
  ],
  inspect: [
    { name: "processor", type: "string", meaning: "Catalog processor identifier." },
    { name: "api", type: "string", meaning: "Catalog API profile for the inspected response." },
    { name: "operation", type: "string", meaning: "Selected inspection operation within the processor." },
    {
      name: "primary",
      type: "matched entry or null",
      meaning: "Matched entry selected as the inspection’s primary outcome.",
    },
    {
      name: "signals[]",
      type: "object array",
      meaning:
        "Result for each recognized response value. Each has the `field` it was extracted from, an `index` for a value in a list (its zero-based position in the original response), and the `result`: a match, an unknown code or a lookup error.",
      members: ["field", "index", "result"],
    },
  ],
  inspectBatch: [
    {
      name: "batch result",
      type: "array of inspection results",
      meaning: "One result per input item in input order. Each item can be an inspection or an error.",
    },
  ],
  detectAndInspect: [
    {
      name: "detectedOperation",
      type: "string",
      meaning:
        "Qualified helper name when one operation matches, including when inspection returns invalid input.",
    },
  ],
  decide: [
    {
      name: "primaryDecision",
      type: "decision, error, or null",
      meaning:
        "Decision or `decision_unavailable` for the primary entry, or null when the report has no primary entry.",
    },
    {
      name: "stops[]",
      type: "object array",
      meaning:
        "Explicit stop actions from all signals in report order, even when the primary is unresolved. Each has `signalIndex`, the zero-based position in `report.signals` for the field, scope and citations, and `action`, the signal’s `stop` or `stop_recurring` base action. An empty list gives no permission to retry.",
      members: ["signalIndex", "action"],
    },
    {
      name: "report",
      type: "inspection",
      meaning: "Full inspection included with a response decision. Its fields are those of `inspect()`.",
    },
    { name: "action", type: "enum", meaning: "Decision’s next step, using the same values as `baseAction`." },
    {
      name: "usedContext",
      type: "array of enum values",
      meaning: "Empty or contains `avs` when address verification was used.",
    },
    {
      name: "wouldChangeWith",
      type: "object array",
      meaning:
        "Empty or lists context that could change the decision’s explanation. Each has `field`, the context key, currently `avs`, and `changes`, the pair `staffText` and `sources`.",
      members: ["field", "changes"],
    },
    {
      name: "staffText",
      type: "string",
      meaning: "Staff-facing explanation drawn from the cited result and applied context.",
    },
  ],
  processors: [
    { name: "processor", type: "string", meaning: "Catalog processor identifier." },
    { name: "api", type: "string", meaning: "Catalog API profile for the response field." },
    {
      name: "fields",
      type: "map of string to integer",
      meaning: "In a processor profile, the number of code values per field path.",
    },
    {
      name: "codePatterns",
      type: "map of string to string, optional",
      meaning: "In a processor profile, regex patterns for fields with custom code grammar.",
    },
  ],
};

/**
 * Rows and members no 0.74.0 example can show: no lookup tab has them, and `rules` is empty on every row. The
 * build fails when one of them shows up, so the list can't go stale.
 */
export const NEVER_SHOWN = [
  "networkDeclineCategory",
  "issuerCode",
  "effectiveFrom",
  "effectiveTo",
  "rules[].id",
  "rules[].effectiveFrom",
  "rules[].effectiveTo",
];

/** The line before detectAndInspect()'s table. */
export const DETECT_INTRO = "The other fields are those of `inspect()`.";

/** The note after lookup()'s examples. `{{shape:<id>}}` stands for that result's JSON. */
export const LOOKUP_NOTE =
  "Over HTTP, the CLI and MCP, an unmapped code’s result leaves out `code`: {{shape:http-lookup-unknown}}.";

/** What a provider helper returns. */
export const PROVIDER_RETURNS =
  "A `lookup()` result. A list field with several populated positions and no `index` returns `multiple_matches`.";
