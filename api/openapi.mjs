import {inspectInputSchema} from "../clients/javascript/inspect-schema.mjs";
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

function noStoreReply(description, schema, headers = {}) {
  return { ...reply(description, schema), headers: { "Cache-Control": noStore, ...headers } };
}

function components() {
  const { $schema, $defs, ...matched } = entry;
  const schemas = {
    ...$defs,
    Matched: { ...matched, title: "Matched lookup", required: [...matched.required, "dataVersion"],
      properties: { ...matched.properties, dataVersion: text } },
    Unknown: object({ reason: { const: "unknown" }, code: text, dataVersion: text }),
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
      Object.entries(vocabulary).map(([name, values]) => [name, array({ type: "string", enum: values })]),
    )) }),
    InspectInput: inspectInputSchema(),
    Signal: object({ field: text, index: { type: "integer", minimum: 0 },
      result: oneOf(ref("Matched"), ref("Unknown"), ref("Invalid")) }, ["field", "result"]),
    Inspection: object({ processor: text, api: text, operation: text,
      primary: oneOf(ref("Matched"), { type: "null" }), signals: array(ref("Signal")) }),
  };
  // The entry contract's local definitions are now OpenAPI schema components.
  return JSON.parse(JSON.stringify(schemas, (key, value) =>
    key === "$ref" && value.startsWith("#/$defs/") ? ref(value.slice("#/$defs/".length)).$ref : value));
}

export function openApi(dataVersion, inspectionLimit) {
  return {
    openapi: "3.1.1", info: { title: "Decline self-hosted API", version: "1" }, "x-dataVersion": dataVersion,
    paths: {
      "/healthz": { get: read("Read service health and catalog version.", object({ ok: { const: true }, dataVersion: text })) },
      "/openapi.json": { get: read("Read the OpenAPI description.", { type: "object" }) },
      "/v1/processors": { get: read("List catalog profiles and field counts.", array(ref("Profile"))) },
      "/v1/{processor}/codes": codeListRoute(),
      "/v1/vocabulary": { get: read("List the entry schema's allowed vocabulary values.", ref("Vocabulary")) },
      "/v1/{processor}/{field}/{code}": lookupRoute(["processor", "field", "code"]),
      "/v1/{processor}/{api}/{field}/{code}": lookupRoute(["processor", "api", "field", "code"]),
      "/v1/inspect": { post: {
        summary: "Inspect the supplied operation response.",
        requestBody: { required: true, description: "UTF-8 JSON, maximum " + inspectionLimit + " bytes.",
          content: json(ref("InspectInput")) },
        responses: {
          200: noStoreReply("Complete inspection of recognized fields.", ref("Inspection")),
          400: noStoreReply("Invalid request or missing operation.", oneOf(ref("Invalid"), ref("OperationRequired"), error("unexpected_query"))),
          405: noStoreReply("Use POST.", error("method_not_allowed"), { Allow: allow("POST") }),
          413: noStoreReply("Request exceeds the byte limit.", error("payload_too_large")),
          415: noStoreReply("Send uncompressed UTF-8 application/json.", error("unsupported_media_type")),
        },
      } },
    },
    components: { schemas: components() },
  };
}
