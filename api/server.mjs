import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { lookup } from "decline";
import catalog from "../data/catalog.json" with { type: "json" };

const assets = new Map();
for (const [path, file, type] of [
  ["/lookup.mjs", "../clients/javascript/lookup.mjs", "text/javascript; charset=utf-8"],
  ["/explorer.mjs", "../web/explorer.mjs", "text/javascript; charset=utf-8"],
  ["/explorer.css", "../web/explorer.css", "text/css; charset=utf-8"],
  ["/icon.png", "../web/icon.png", "image/png"],
  ["/wordmark.png", "../web/wordmark.png", "image/png"],
]) {
  assets.set(path, { type, body: await readFile(new URL(file, import.meta.url)) });
}
const template = await readFile(new URL("../web/index.html", import.meta.url), "utf8");
const page = template.replace("__CATALOG_JSON__", () => JSON.stringify(catalog).replaceAll("<", "\\u003c"));

function json(response, status, body) {
  response.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
  });
  response.end(JSON.stringify(body));
}

const server = createServer(({ method, url }, response) => {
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
  const asset = assets.get(url);
  if (asset) {
    response.writeHead(200, { "Content-Type": asset.type });
    return response.end(asset.body);
  }
  if (url === "/") {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    return response.end(page);
  }
  return json(response, 404, { error: "route_not_found" });
});

server.listen(Number(process.env.PORT ?? 3000), "127.0.0.1", () => {
  console.log(`Local preview at http://127.0.0.1:${server.address().port}`);
});
