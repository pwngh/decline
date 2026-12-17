import {inspectInputSchema} from "../clients/javascript/inspect-schema.mjs";
import decision from "../contracts/decision.schema.json" with { type: "json" };
import entry from "../contracts/entry.schema.json" with { type: "json" };
import { vocabulary } from "./catalog.mjs";

const text = { type: "string" };
const ref = name => ({ $ref: "#/components/schemas/" + name });
const object = (properties, required = Object.keys(properties)) => ({
  type: "object", required, properties, additionalProperties: false,
});
const array = items => ({ type: "array", items });
const error = (...codes) => object({ error: { type: "string", enum: codes } });
const oneOf = (...choices) => ({ oneOf: choices });
const json = schema => ({ "application/json": { schema } });
const reply = (description, schema) => ({ description, content: json(schema) });
const queryError = reply("Query parameters are unsupported.", error("unexpected_query"));
const etag = { description: "Strong validator for these response bytes.", schema: text };
const noStore = { description: "Prevents caches from storing this response.", schema: { const: "no-store" } };
const allow = method => ({ description: "Supported request method.", schema: { const: method } });
const cache = { description: "Revalidate before reuse.", schema: { const: "no-cache" } };

function read(summary, schema, parameters = []) {
  return {
    summary,
    parameters: [...parameters, { name: "If-None-Match", in: "header", schema: text }],
    responses: {
      200: { ...reply(summary, schema), headers: { ETag: etag, "Cache-Control": cache } },
      304: { description: "The selected representation is unchanged.", headers: { ETag: etag, "Cache-Control": cache } },
      400: queryError,
      405: { ...reply("Use GET.", error("method_not_allowed")), headers: { Allow: allow("GET") } },
    },
  };
}

function lookupRoute(fields) {
  const params = fields.map(name => ({ name, in: "path", required: true, schema: text }));
  const get = read("Look up an exact code and response field.", ref("Matched"), params);
  get.responses[400] = reply("Invalid lookup or query parameters.", error("invalid_input", "unexpected_query"));
  get.responses[404] = noStoreReply("Well-formed code with no catalog entry.", ref("Unknown"));
  return { get };
}

function codeListRoute() {
  const get = read("List every covered code grouped by API and exact response field.", ref("ProcessorCodes"),
    [{ name: "processor", in: "path", required: true, schema: text }]);
  get.responses[400] = reply("Invalid processor path or query parameters.", error("invalid_input", "unexpected_query"));
  get.responses[404] = noStoreReply("Processor absent from this catalog.", error("unknown_processor"));
  return { get };
}

function changelogRoute() {
  const get = read("Read the catalog changes between two data versions.", ref("Changelog"), [
    { name: "file", in: "path", required: true, description: "The data version followed by .json.",
      schema: { type: "string", pattern: "^[A-Za-z0-9][A-Za-z0-9.+-]*\\.json$" } },
  ]);
  get.responses[400] = reply("Invalid path encoding or query parameters.", error("invalid_input", "unexpected_query"));
  get.responses[404] = noStoreReply("Changelog absent from this installation.", error("unknown_changelog"));
  return { get };
}

function decisionRoute(input, limit) {
  const parameters = Object.entries(input.properties).map(([name, schema]) => ({
    name, in: "query", required: input.required.includes(name), schema,
  }));
  const get = read("Get the cited next step for one response field.", ref("Decision"), parameters);
  get.description = input.description + " To decide on a complete response, send it to POST /v1/decide.";
  get["x-query-schema"] = ref("DecisionInput");
  get.responses[400] = noStoreReply("Invalid, ambiguous or unsupported input.", ref("DecisionInvalid"));
  get.responses[404] = noStoreReply("Code absent from the selected field.", ref("DecisionUnknown"));
  get.responses[422] = noStoreReply("This entry requires a decision rule the service cannot apply.", ref("DecisionUnavailable"));
  const { post } = inspectionRoute("Get the next step, explicit stops and full inspection for a complete response.",
    ref("InspectInput"), ref("ResponseDecision"), [ref("Invalid"), ref("OperationRequired")], limit);
  post.responses[200].description = "The decision, including when the primary outcome is unresolved.";
  get.responses[405] = post.responses[405] =
    noStoreReply("Use GET or POST.", error("method_not_allowed"), { Allow: allow("GET, POST") });
  return { get, post };
}

function noStoreReply(description, schema, headers = {}) {
  return { ...reply(description, schema), headers: { "Cache-Control": noStore, ...headers } };
}

function components() {
  const { $schema, $defs, ...matched } = entry;
  const snapshot = object({ dataVersion: text, sha256: {
    type: "string", pattern: "^[0-9a-f]{64}$", description: "SHA-256 of the exact catalog.json bytes.",
  } });
  const rows = array({ type: "object" });
  const changes = object({ added: rows, removed: rows, changed: rows });
  const schemas = {
    ...$defs,
    ...decision.$defs,
    Matched: { ...matched, title: "Matched lookup", required: [...matched.required, "dataVersion"],
      properties: { ...matched.properties, dataVersion: text } },
    Unknown: decision.$defs.DecisionUnknown,
    Invalid: error("invalid_input"),
    OperationRequired: object({ error: { const: "operation_required" }, operations: array(text) }),
    Profile: object({
      processor: text, api: text, fields: { type: "object", additionalProperties: { type: "integer" } },
      codePatterns: { type: "object", additionalProperties: text },
    }, ["processor", "api", "fields"]),
    ProcessorCodes: object({ processor: text, dataVersion: text, profiles: array(object({
      api: text, fields: { type: "object", additionalProperties: { ...array(text), uniqueItems: true } },
    })) }),
    Vocabulary: object({ dataVersion: text, vocabulary: object(Object.fromEntries(
      Object.entries(vocabulary).map(([name, values]) => [name, array({ enum: values })]),
    )) }),
    Version: object({ dataVersion: text, changelog: {
      type: "string", format: "uri-reference", description: "Resolve this relative link against the version response URL.",
    } }),
    Changelog: object({ before: snapshot, after: snapshot, entries: changes, fields: changes }),
    InspectInput: inspectInputSchema(),
    Signal: object({ field: text, index: { type: "integer", minimum: 0 },
      result: oneOf(ref("Matched"), ref("Unknown"), ref("Invalid")) }, ["field", "result"]),
    ResponseDecision: object({
      primaryDecision: oneOf(ref("Decision"), ref("DecisionUnavailable"), { type: "null" }),
      stops: array(ref("DecisionStop")), report: ref("Inspection"),
    }),
    Inspection: object({ processor: text, api: text, operation: text,
      primary: oneOf(ref("Matched"), { type: "null" }), signals: array(ref("Signal")) }),
    InspectionItem: oneOf(ref("Inspection"), ref("Invalid"), ref("OperationRequired")),
    AmbiguousOperation: object({ error: { const: "ambiguous_operation" }, candidates: array(text) }),
    DetectedInvalid: object({ error: { const: "invalid_input" }, detectedOperation: text }),
  };
  schemas.DetectedInspection = object({...schemas.Inspection.properties, detectedOperation: text});
  // Bundle both file-based contracts into the self-contained HTTP description.
  const entryProperty = "entry.schema.json#/properties/";
  return JSON.parse(JSON.stringify(schemas, (key, value) => {
    if (value?.$ref?.startsWith(entryProperty)) {
      const { $ref, ...annotations } = value;
      return { ...entry.properties[$ref.slice(entryProperty.length)], ...annotations };
    }
    if (key === "$ref" && value.startsWith("#/$defs/")) return ref(value.slice("#/$defs/".length)).$ref;
    return value;
  }));
}

function inspectionRoute(summary, input, result, errors, limit, maxItems) {
  return { post: {
    summary,
    requestBody: { required: true, description: "UTF-8 JSON, maximum " + limit + " bytes.",
      content: json(input) },
    responses: {
      200: noStoreReply("Inspection results.", result),
      400: noStoreReply("Invalid, unsupported or ambiguous request.", oneOf(...errors, error("unexpected_query"))),
      405: noStoreReply("Use POST.", error("method_not_allowed"), { Allow: allow("POST") }),
      413: noStoreReply(maxItems ? "Request exceeds the byte or batch item limit." : "Request exceeds the byte limit.",
        maxItems ? oneOf(error("payload_too_large"), ref("Invalid")) : error("payload_too_large")),
      415: noStoreReply("Send uncompressed UTF-8 application/json.", error("unsupported_media_type")),
    },
  } };
}

export function openApi(dataVersion, inspectionLimit, maxBatchItems) {
  const schemas = components();
  return {
    openapi: "3.1.1", info: { title: "Decline self-hosted API", version: "1" }, "x-dataVersion": dataVersion,
    paths: {
      "/healthz": { get: read("Read service health and catalog version.", object({ ok: { const: true }, dataVersion: text })) },
      "/openapi.json": { get: read("Read the OpenAPI description.", { type: "object" }) },
      "/v1/processors": { get: read("List catalog profiles and field counts.", array(ref("Profile"))) },
      "/v1/{processor}/codes": codeListRoute(),
      "/v1/decide": decisionRoute(schemas.DecisionInput, inspectionLimit),
      "/v1/vocabulary": { get: read("List the entry schema's allowed vocabulary values.", ref("Vocabulary")) },
      "/v1/version": { get: read("Read the bundled data version and its changelog link.", ref("Version")) },
      "/v1/changelogs/{file}": changelogRoute(),
      "/v1/{processor}/{field}/{code}": lookupRoute(["processor", "field", "code"]),
      "/v1/{processor}/{api}/{field}/{code}": lookupRoute(["processor", "api", "field", "code"]),
      "/v1/inspect": inspectionRoute("Inspect the supplied operation response.", ref("InspectInput"),
        ref("Inspection"), [ref("Invalid"), ref("OperationRequired")], inspectionLimit),
      "/v1/inspect/batch": inspectionRoute("Inspect a list in input order against one catalog snapshot.",
        { ...array(ref("InspectInput")), maxItems: maxBatchItems }, array(ref("InspectionItem")),
        [ref("Invalid")], inspectionLimit, maxBatchItems),
      "/v1/inspect/detect": inspectionRoute("Identify one operation from a parsed response and inspect it.",
        { type: "object" }, ref("DetectedInspection"),
        [ref("Invalid"), ref("DetectedInvalid"), error("unrecognized_operation"), ref("AmbiguousOperation")],
        inspectionLimit),
    },
    components: { schemas },
  };
}
