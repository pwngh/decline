import { createServer } from "node:http";
import { inspect, lookup } from "decline";
import catalog from "../data/catalog.json" with { type: "json" };

const inspectionLimit = 64 * 1024;
const jsonMediaType = /^application\/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:utf-8|"utf-8"))?$/i;
const utf8 = new TextDecoder("utf-8", { fatal: true });

function json(response, status, body) {
  response.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
  });
  response.end(JSON.stringify(body));
}

function tooLarge(response) {
  response.setHeader("Connection", "close");
  return json(response, 413, { error: "payload_too_large" });
}

async function inspection(request, response) {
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
  const result = inspect(input);
  return json(response, result.error ? 400 : 200, result);
}

const server = createServer((request, response) => {
  const { method, url } = request;
  if (url === "/v1/inspect" || url.startsWith("/v1/inspect?")) return inspection(request, response);
  if (method !== "GET") {
    response.setHeader("Allow", "GET");
    return json(response, 405, { error: "method_not_allowed" });
  }
  if (url.includes("?")) {
    return json(response, 400, { error: "unexpected_query" });
  }
  if (url === "/v1/processors") {
    return json(response, 200, catalog.processors);
  }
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
      const result = lookup(input);
      if (result.error) return json(response, 400, result);
      return json(response, result.sources ? 200 : 404, result);
    }
  }
  return json(response, 404, { error: "route_not_found" });
});

server.listen(Number(process.env.PORT ?? 3000), "127.0.0.1", () => {
  console.log(`Local API at http://127.0.0.1:${server.address().port}`);
});
