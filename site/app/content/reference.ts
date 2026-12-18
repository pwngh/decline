// The API Reference's tables. `Backticks` mark code in every cell after the first.
import type { DecisionResult, DetectionResult, InspectResult, Issue, ResponseResult } from "@pwngh/decline";
import decisionContext from "../../../clients/decision-context.json";

export type Parameter = [name: string, type: string, required: string, allowed: string, about: string];

export interface Call {
  name: string;
  anchor: string;
  /** An older published anchor for the same section. */
  alias?: string;
  summary: string;
  signatures: { JavaScript: string; Python: string; PHP: string };
  parameters: Parameter[];
}

const PROCESSOR: Parameter = [
  "input.processor",
  "string",
  "Required",
  "Catalog processor ID",
  "Processor to look up.",
];

const { avs } = decisionContext;
const avsCodes = Object.entries(avs.primaryFields).map(
  ([field, codes]) => `\`${field}\` (${codes.join(", ")})`,
);
const AVS: Parameter = [
  "input.avs",
  "string",
  "Optional for a field decision",
  `One uppercase ASCII letter present in \`${avs.field}\``,
  `Context from the same \`${avs.processor}\` / \`${avs.api}\` response for ${avsCodes.join(", ")}. It can add staff text and sources.`,
];

const CATALOG_OPTIONS: Parameter[] = [
  [
    "options",
    "object / array",
    "Optional",
    "Catalog pin below",
    "JavaScript options object or PHP options array.",
  ],
  [
    "options.expectedCatalogSha256 / expected_catalog_sha256",
    "string",
    "Omitted",
    "64 hexadecimal characters",
    "Pin the catalog for this call. Python accepts this as a keyword argument.",
  ],
];

export const CALLS: Call[] = [
  {
    name: "lookup",
    anchor: "lookup",
    summary: "Look up a code in an exact catalog scope.",
    signatures: {
      JavaScript: "lookup(input: LookupInput, options?: CatalogOptions): LookupResult",
      Python: "lookup(input: LookupInput, *, expected_catalog_sha256=…) -> LookupResult",
      PHP: String.raw`\Decline\lookup($input, array $options = []): array`,
    },
    parameters: [
      ["input", "object / mapping", "Required", "Lookup request", "Pass the following keys."],
      PROCESSOR,
      [
        "input.api",
        "string",
        "Optional",
        "Catalog API profile ID",
        "Required if the field exists in several profiles.",
      ],
      ["input.field", "string", "Required", "Catalog field path", "Scope for the code."],
      [
        "input.code",
        "string",
        "Required",
        "Printable ASCII matching the field pattern",
        "Exact value, including leading zeros. Use canonical decimal for integer fields.",
      ],
      ...CATALOG_OPTIONS,
    ],
  },
  {
    name: "inspect",
    anchor: "inspect",
    summary: "Read the primary result and other recognized signals from one gateway response.",
    signatures: {
      JavaScript: "inspect(input: InspectInput, options?: CatalogOptions): InspectResult",
      Python: "inspect(input: InspectInput, *, expected_catalog_sha256=…) -> InspectionResult",
      PHP: String.raw`\Decline\inspect(mixed $input = null, array $options = []): array`,
    },
    parameters: [
      ["input", "object / mapping", "Required", "Inspection request", "Pass the following keys."],
      [
        "input.processor",
        "string",
        "Required",
        "Processor IDs in the operation table below",
        "Catalog processor ID.",
      ],
      [
        "input.operation",
        "string",
        "Required for processors with several operations",
        "Operation column below",
        "The operation name. Omit it to use the processor’s sole operation.",
      ],
      [
        "input.response",
        "operation-specific",
        "Required",
        "See provider operations",
        "Gateway response in the format accepted by the operation.",
      ],
      ...CATALOG_OPTIONS,
    ],
  },
  {
    name: "inspectBatch",
    anchor: "inspect-batch",
    alias: "inspectBatch",
    summary: "Inspect a list of requests against one catalog snapshot in input order.",
    signatures: {
      JavaScript:
        "inspectBatch(items: unknown, options?: CatalogOptions): InspectResult[] | InvalidInput | CatalogIntegrityFailed",
      Python:
        "inspect_many(items: object, *, expected_catalog_sha256=…) -> list[InspectionResult] | InvalidInput | CatalogIntegrityFailed",
      PHP: String.raw`\Decline\inspectBatch(mixed $items, array $options = []): array`,
    },
    parameters: [
      ["items", "array / list", "Required", "0–1,000 items", "Results stay at their original positions."],
      [
        "items[]",
        "inspection request",
        "Per item",
        "Same request keys as `inspect`",
        "An invalid item produces its own `invalid_input` result.",
      ],
      ...CATALOG_OPTIONS,
    ],
  },
  {
    name: "detectAndInspect",
    anchor: "detect-and-inspect",
    alias: "detectAndInspect",
    summary: "Identify a single operation from response structure and inspect it.",
    signatures: {
      JavaScript: "detectAndInspect(input: unknown, options?: CatalogOptions): DetectionResult",
      Python: "detect_and_inspect(input: object, *, expected_catalog_sha256=…) -> DetectionResult",
      PHP: String.raw`\Decline\detectAndInspect(mixed $input, array $options = []): array`,
    },
    parameters: [
      [
        "input",
        "parsed object / mapping",
        "Required",
        "Parsed gateway response",
        "Pass the response body directly. Detection examines operation-specific properties and wrappers.",
      ],
      ...CATALOG_OPTIONS,
    ],
  },
  {
    name: "decide",
    anchor: "decide",
    summary: "Resolve the action for an exact field or the primary signal in a gateway response.",
    signatures: {
      JavaScript:
        "decide(input: FieldDecisionInput | ResponseDecisionInput, options?: CatalogOptions): DecisionResult | ResponseDecisionResult",
      Python:
        "decide(input: DecisionInput | InspectInput, *, expected_catalog_sha256=…) -> DecisionResult | ResponseDecisionResult | CatalogIntegrityFailed",
      PHP: String.raw`\Decline\decide(mixed $input = null, array $options = []): array`,
    },
    parameters: [
      [
        "input",
        "object / mapping",
        "Required",
        "Field decision or inspection request",
        "Use an exact code and optional context, or use the inspection request keys with a response.",
      ],
      PROCESSOR,
      [
        "input.api",
        "string",
        "Field decision only",
        "Catalog API profile ID",
        "Required if the field exists in several profiles.",
      ],
      [
        "input.field",
        "string",
        "Field decision only",
        "Catalog field path",
        "Defaults to the processor’s sole code field. Required if there are several code fields.",
      ],
      [
        "input.code",
        "string",
        "Required for a field decision",
        "Printable ASCII matching the field pattern",
        "Exact value, including leading zeros. Use canonical decimal for integer fields.",
      ],
      [
        "input.operation",
        "string",
        "Response decision only",
        "Operation column below",
        "Required for processors with several operations.",
      ],
      [
        "input.response",
        "operation-specific",
        "Required for a response decision",
        "See provider operations",
        "Gateway response in the format accepted by the operation.",
      ],
      AVS,
      ...CATALOG_OPTIONS,
    ],
  },
  {
    name: "customerText",
    anchor: "customer-text",
    alias: "customerText",
    summary: "Return reviewed checkout text when the SDK recognizes a supported Stripe error.",
    signatures: {
      JavaScript: "customerText(input: InspectInput): string | null",
      Python: "customer_text(input: InspectInput | None = None) -> str | None",
      PHP: String.raw`\Decline\customerText(mixed $input = null): ?string`,
    },
    parameters: [
      [
        "input",
        "object / mapping",
        "Required for text",
        "Stripe inspection request",
        "Pass the following keys.",
      ],
      ["input.processor", "string", "Required", "`stripe`", "Catalog processor ID."],
      ["input.operation", "string", "Defaults to `error`", "`error`", "Stripe inspection operation."],
      [
        "input.response",
        "object",
        "Required",
        "Parsed `{error}` envelope",
        "Contains the Stripe error object.",
      ],
      ["input.response.error", "object", "Required", "Stripe card error", "Pass the fields below."],
      ["input.response.error.type", "string", "Required", "`card_error`", "Stripe error type."],
      [
        "input.response.error.code",
        "string",
        "Required",
        "`card_declined` or the value of `decline_code`",
        "Stripe error code.",
      ],
      [
        "input.response.error.decline_code",
        "string",
        "Required",
        "A supported Stripe decline code",
        "Selects the reviewed checkout text.",
      ],
      [
        "input.response.error.message / doc_url / request_log_url / charge / param",
        "string or null",
        "Optional",
        "Stripe diagnostic values",
        "These fields do not contribute to the returned text.",
      ],
    ],
  },
  {
    name: "processors",
    anchor: "processors",
    summary: "List the catalog profiles and the fields available for direct lookup.",
    signatures: {
      JavaScript: "processors(options?: CatalogOptions): ProcessorProfile[] | CatalogIntegrityFailed",
      Python: "processors(*, expected_catalog_sha256=…) -> list[ProcessorProfile] | CatalogIntegrityFailed",
      PHP: String.raw`\Decline\processors(array $options = []): array`,
    },
    parameters: CATALOG_OPTIONS,
  },
  {
    name: "decline.<provider>.<operation>",
    anchor: "provider-operations",
    summary: "Extract and look up one field from a provider response.",
    signatures: {
      JavaScript:
        "decline.<provider>.<operation>(response: unknown, options?: { field?: string; index?: number }): ResponseResult",
      Python: "decline.<provider>.<operation>(body, *, field=…, index=…) -> ProviderResult",
      PHP: String.raw`\Decline\decline()-><provider>-><operation>($body, $options = []): array`,
    },
    parameters: [
      [
        "response / body",
        "object or text",
        "Required",
        "Operation-specific format below",
        "Original gateway response.",
      ],
      [
        "options",
        "object / array",
        "Optional",
        "`field` and `index`",
        "In Python, pass these as keyword arguments.",
      ],
      [
        "options.field / field",
        "string",
        "Operation default",
        "Primary and additional fields in the operation table",
        "Select a specific response field. With no field supplied, the helper selects a primary field.",
      ],
      [
        "options.index / index",
        "integer",
        "Omitted",
        "0–9,007,199,254,740,991",
        "Zero-based position in the original list. Omit it to select the sole populated position.",
      ],
      [
        "input",
        "object / mapping",
        "Required for `authorizeNet.status`",
        "`{code}`",
        "The status helper takes a lookup key as its only argument.",
      ],
      [
        "input.code",
        "string",
        "Required for `authorizeNet.status`",
        "Exact catalog code for the status field",
        "Value of `transactionResponse.responseCode`.",
      ],
    ],
  },
];

type ErrorName = Extract<
  DecisionResult | DetectionResult | InspectResult | ResponseResult,
  { error: string }
>["error"];

/**
 * What causes each error and the fields that come with it. `{{shape:<id>}}` stands for a result from
 * site/app/returns/examples.json, and `shape` names the one each error's preview shows.
 */
export const ERRORS: Record<ErrorName, { trigger: string; fields: string; shape: string }> = {
  invalid_input: {
    trigger:
      "Malformed or unsupported input, invalid lookup scope or code grammar, or malformed batch or item.",
    fields:
      "{{shape:invalid-input}}. Decisions may add `issue`, as in {{shape:issue-field-required}}. Detection adds `detectedOperation` when exactly one operation matched.",
    shape: "invalid-input",
  },
  multiple_matches: {
    trigger:
      "A provider helper found several populated positions for the selected field and no index was supplied.",
    fields:
      "{{shape:multiple-matches}} for two Square error codes. When the positions aren’t 0, 1, 2 and so on, it adds `indices`, as in {{shape:multiple-matches-indices}}.",
    shape: "multiple-matches-indices",
  },
  operation_required: {
    trigger: "The processor has several inspection operations and the request omitted the operation.",
    fields: "Lists the available short operation names, as in {{shape:operation-required}} for Authorize.net.",
    shape: "operation-required",
  },
  ambiguous_operation: {
    trigger: "Several structural operation signatures match the parsed response.",
    fields: "Lists the sorted qualified helper names, as in {{shape:ambiguous-operation}}.",
    shape: "ambiguous-operation",
  },
  unrecognized_operation: {
    trigger: "The input is not a parsed response object, or no structural operation signature matches it.",
    fields: "{{shape:unrecognized-operation}}.",
    shape: "unrecognized-operation",
  },
  decision_unavailable: {
    trigger: "The entry or context requires rule evaluation outside the supported offline decision path.",
    fields: "{{shape:decision-unavailable}}. Response decisions can return this object under `primaryDecision`.",
    shape: "decision-unavailable",
  },
  catalog_integrity_failed: {
    trigger:
      "A supplied pin is malformed, fails to match, or the pinned catalog cannot be read or decoded.",
    fields: "{{shape:catalog-integrity-failed}}.",
    shape: "catalog-integrity-failed",
  },
};

export const ISSUES: Record<Issue, string> = {
  invalid_parameters:
    "The request is malformed or includes an unexpected key such as an unsupported context key.",
  field_required: "The processor has more than one field and the request omits the field.",
  api_required: "The field occurs in multiple API profiles and the request omits the API.",
  invalid_lookup: "The scope or code format is invalid.",
  unsupported_context: "The matched field and code do not accept AVS context.",
  invalid_avs: "The AVS value is malformed or has no match in the eligible AVS field.",
};
