const keys = ["processor", "api", "field", "code"];
const required = ["processor", "field", "code"];

export function lookupIn(catalog, input) {
  if (!input || typeof input !== "object" ||
      !required.every(key => Object.hasOwn(input, key)) ||
      Reflect.ownKeys(input).some(key => !keys.includes(key))) {
    return { error: "invalid_input" };
  }

  const { processor, field, code } = input;
  const api = Object.hasOwn(input, "api") ? input.api : "json";
  const source = catalog.processors.find(row => row.processor === processor && row.api === api);
  if (!source || typeof field !== "string" || !Object.hasOwn(source.fields, field) ||
      typeof code !== "string" || code.length < 1 || code.length > 2 || /[^0-9]/.test(code)) {
    return { error: "invalid_input" };
  }

  const entry = catalog.entries.find(row =>
    row.processor === processor && row.api === api && row.field === field && row.code === code
  );
  const dataVersion = catalog.dataVersion;
  return entry ? { ...structuredClone(entry), dataVersion } : { reason: "unknown", code, dataVersion };
}
