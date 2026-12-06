import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import entry from "../contracts/entry.schema.json" with { type: "json" };

import { storedEntries } from "../clients/javascript/catalog-format.mjs";

export const vocabulary = Object.fromEntries(Object.entries(entry.properties)
  .filter(([, field]) => Array.isArray(field.enum))
  .map(([name, field]) => [name, field.enum]));

export function loadChangelogs(directory, dataVersion, catalogBytes) {
  const reports = new Map();
  const catalogHash = createHash("sha256").update(catalogBytes).digest("hex");
  for (const file of readdirSync(directory, { withFileTypes: true })) {
    if (!file.isFile() || !file.name.endsWith(".json")) continue;
    const bytes = readFileSync(join(directory, file.name));
    const { after } = JSON.parse(bytes);
    if (typeof after?.dataVersion !== "string" || file.name !== after.dataVersion + ".json") {
      throw new Error("Changelog version does not match its filename: " + file.name);
    }
    if (after.dataVersion === dataVersion && after.sha256 !== catalogHash) {
      throw new Error("Changelog SHA-256 does not match data/catalog.json: " + file.name);
    }
    reports.set(file.name, bytes);
  }
  if (!reports.has(dataVersion + ".json")) throw new Error("Missing changelog for data version " + dataVersion);
  return reports;
}

function fieldCodes(rows) {
  const codes = new Set();
  for (const { code, codeRange } of rows) {
    if (!codeRange) {
      codes.add(code);
      continue;
    }
    const { first, last } = codeRange;
    const end = BigInt(last);
    for (let value = BigInt(first); value <= end; value++) {
      codes.add(value.toString().padStart(first.length, "0"));
    }
  }
  return [...codes].sort();
}

export function* processorCodeLists(catalog) {
  const rowsByProcessor = Map.groupBy(storedEntries(catalog), row => row.processor);
  for (const [processor, rows] of rowsByProcessor) {
    const profiles = [];
    for (const [api, apiRows] of Map.groupBy(rows, row => row.api)) {
      const rowsByField = Map.groupBy(apiRows, row => row.field);
      const fields = Object.fromEntries(Array.from(rowsByField, ([field, matches]) => [field, fieldCodes(matches)]));
      profiles.push({ api, fields });
    }
    yield { processor, dataVersion: catalog.dataVersion, profiles };
  }
}
