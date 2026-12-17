import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { join } from "node:path";
import { detectAndInspect, inspect, inspectBatch, lookup } from "@pwngh/decline";
import { withCatalog } from "../clients/javascript/catalog-integrity.mjs";
import { decideIn } from "../clients/javascript/decision.mjs";
import { maxBatchItems } from "../clients/javascript/inspection.mjs";
import { decideResponse, transportResult } from "../clients/javascript/transport-result.mjs";
import { loadChangelogs, processorCodeLists, vocabulary } from "./catalog.mjs";
import { openApi } from "./openapi.mjs";

const inspectionRoutes = new Map([
  ["/v1/inspect", inspect],
  ["/v1/inspect/batch", inspectBatch],
  ["/v1/inspect/detect", detectAndInspect],
]);
const inspectionLimit = 64 * 1024;
const jsonMediaType = /^application\/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:utf-8|"utf-8"))?$/i;
const utf8 = new TextDecoder("utf-8", { fatal: true });

function matchesEntityTag(header, tag) {
  if (!header) return false;
  if (header.trim() === "*") return true;
  // Commas are valid inside a quoted entity tag. Weak comparison ignores W/.
  const member = /[ \t]*(?:(?:W\/)?("[\x21\x23-\x7e\x80-\xff]*")[ \t]*)?(?:,|$)/gy;
  let matches = false;
  while (member.lastIndex < header.length) {
    const match = member.exec(header);
    if (!match || !match[0].length) return false;
    if (match[1] === tag) matches = true;
  }
  return matches;
}

function byteRepresentation(bytes) {
  const tag = '"' + createHash("sha256").update(bytes).digest("base64url") + '"';
  return { bytes, tag };
}

function representation(body) {
  return byteRepresentation(JSON.stringify(body));
}

const startup = withCatalog(undefined, (catalog, bytes) => ({catalog, bytes}));
const catalog = startup.catalog ?? {dataVersion: null, processors: [], entriesByScope: {}};
const changelogs = new Map();
for (const [file, bytes] of startup.error ? [] :
  loadChangelogs(join(import.meta.dirname, "changelogs"), catalog.dataVersion, startup.bytes)) {
  changelogs.set(file, byteRepresentation(bytes));
}
const references = new Map([
  ["/healthz", representation({ ok: true, dataVersion: catalog.dataVersion })],
  ["/openapi.json", representation(openApi(catalog.dataVersion, inspectionLimit, maxBatchItems))],
  ["/v1/processors", representation(catalog.processors)],
  ["/v1/vocabulary", representation({ dataVersion: catalog.dataVersion, vocabulary })],
  ["/v1/version", representation({
    dataVersion: catalog.dataVersion, changelog: "changelogs/" + encodeURIComponent(catalog.dataVersion) + ".json",
  })],
]);
const codeLists = new Map(Array.from(processorCodeLists(catalog), listing =>
  [listing.processor, representation(listing)]));

function read(request, response, { bytes, tag }) {
  response.setHeader("Cache-Control", "no-cache");
  response.setHeader("ETag", tag);
  if (matchesEntityTag(request.headers["if-none-match"], tag)) {
    response.writeHead(304);
    return response.end();
  }
  response.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
  return response.end(bytes);
}

function json(response, status, body) {
  response.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
  });
  response.end(JSON.stringify(body));
}

function tooLarge(response) {
  response.setHeader("Connection", "close");
  return json(response, 413, { error: "payload_too_large" });
}

function decisionInput(query) {
  // URLSearchParams tolerates malformed escapes and replaces invalid UTF-8.
  try {
    decodeURIComponent(query);
  } catch {
    return null;
  }
  const input = Object.create(null);
  for (const [name, value] of new URLSearchParams(query)) {
    if (Object.hasOwn(input, name)) return null;
    input[name] = value;
  }
  return input;
}

// GET answers for one field. POST reads a whole response, as inspection does.
function decision(request, response) {
  if (request.method === "POST") return inspection(request, response, decideResponse);
  response.setHeader("Cache-Control", "no-store");
  if (request.method !== "GET") {
    response.setHeader("Allow", "GET, POST");
    return json(response, 405, { error: "method_not_allowed" });
  }
  const query = request.url.slice("/v1/decide".length);
  const result = decideIn(catalog, decisionInput(query));
  if (result.error === "decision_unavailable") return json(response, 422, result);
  if (result.error) return json(response, 400, result);
  if (!result.sources) return json(response, 404, result);
  return read(request, response, representation(result));
}

async function inspection(request, response, handler) {
  response.setHeader("Cache-Control", "no-store");
  if (request.method !== "POST") {
    response.setHeader("Allow", "POST");
    return json(response, 405, { error: "method_not_allowed" });
  }
  if (request.url.includes("?")) {
    return json(response, 400, { error: "unexpected_query" });
  }
  const encoding = request.headers["content-encoding"];
  if (!jsonMediaType.test(request.headers["content-type"] ?? "") ||
      (encoding !== undefined && encoding.toLowerCase() !== "identity")) {
    return json(response, 415, { error: "unsupported_media_type" });
  }
  if (Number(request.headers["content-length"]) > inspectionLimit) return tooLarge(response);

  let input;
  try {
    const chunks = [];
    let size = 0;
    // Keep the socket writable long enough to deliver a 413 on a chunked request.
    for await (const chunk of request.iterator({ destroyOnReturn: false })) {
      size += chunk.length;
      if (size > inspectionLimit) return tooLarge(response);
      chunks.push(chunk);
    }
    input = JSON.parse(utf8.decode(Buffer.concat(chunks, size)));
  } catch {
    if (!response.destroyed) return json(response, 400, { error: "invalid_input" });
    return;
  }
  if (handler === inspectBatch && Array.isArray(input) && input.length > maxBatchItems) {
    return json(response, 413, { error: "invalid_input" });
  }
  const result = transportResult(handler(input));
  return json(response, result.error === "catalog_integrity_failed" ? 503 : result.error ? 400 : 200, result);
}

const server = createServer((request, response) => {
  const { method, url } = request;
  response.setHeader("Access-Control-Allow-Origin", "*");
  if (startup.error) {
    response.setHeader("Cache-Control", "no-store");
    return json(response, 503, startup);
  }
  const inspectionHandler = inspectionRoutes.get(url.split("?", 1)[0]);
  if (inspectionHandler) return inspection(request, response, inspectionHandler);
  if (url === "/v1/decide" || url.startsWith("/v1/decide?")) return decision(request, response);
  if (method !== "GET") {
    response.setHeader("Allow", "GET");
    return json(response, 405, { error: "method_not_allowed" });
  }
  if (url.includes("?")) {
    return json(response, 400, { error: "unexpected_query" });
  }
  if (references.has(url)) return read(request, response, references.get(url));
  if (url.startsWith("/v1/")) {
    const parts = url.slice(4).split("/");
    if (parts.length >= 2 && parts.length <= 4) {
      const names = parts.length === 4 ? ["processor", "api", "field", "code"] : ["processor", "field", "code"];
      let input;
      try {
        input = Object.fromEntries(parts.map((part, i) => [names[i], decodeURIComponent(part)]));
      } catch {
        return json(response, 400, { error: "invalid_input" });
      }
      if (parts.length === 2 && input.processor === "changelogs") {
        const report = changelogs.get(input.field);
        if (report) return read(request, response, report);
        response.setHeader("Cache-Control", "no-store");
        return json(response, 404, { error: "unknown_changelog" });
      }
      if (parts.length === 2 && input.field === "codes") {
        if (!input.processor || input.processor.length > 128) return json(response, 400, { error: "invalid_input" });
        const listing = codeLists.get(input.processor);
        if (listing) return read(request, response, listing);
        response.setHeader("Cache-Control", "no-store");
        return json(response, 404, { error: "unknown_processor" });
      }
      const result = transportResult(lookup(input));
      if (result.error) return json(response, 400, result);
      if (!result.sources) {
        response.setHeader("Cache-Control", "no-store");
        return json(response, 404, result);
      }
      return read(request, response, representation(result));
    }
  }
  return json(response, 404, { error: "route_not_found" });
});

server.listen(Number(process.env.PORT ?? 3000), process.env.HOST || "127.0.0.1", () => {
  const { address, port, family } = server.address();
  const host = family === "IPv6" ? `[${address}]` : address;
  console.log(`Local API at http://${host}:${port}`);
});
