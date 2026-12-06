import entry from "../contracts/entry.schema.json" with { type: "json" };

export const vocabulary = Object.fromEntries(Object.entries(entry.properties)
  .filter(([, field]) => Array.isArray(field.enum))
  .map(([name, field]) => [name, field.enum]));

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
  const rowsByProcessor = Map.groupBy(catalog.entries, row => row.processor);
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
