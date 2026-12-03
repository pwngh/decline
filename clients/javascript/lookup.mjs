const keys = ["processor", "api", "field", "code"];
const required = ["processor", "field", "code"];

export function lookupIn(catalog, input) {
  if (!input || typeof input !== "object" ||
      !required.every(key => Object.hasOwn(input, key)) ||
      Reflect.ownKeys(input).some(key => !keys.includes(key) || typeof input[key] !== "string" ||
        !input[key].length || input[key].length > 128)) {
    return { error: "invalid_input" };
  }

  const { processor, field, code } = input;
  const candidates = catalog.processors.filter(row => row.processor === processor &&
    (!Object.hasOwn(input, "api") || row.api === input.api));
  const source = candidates.find(row => Object.hasOwn(row.fields, field));
  if (!source || candidates.some(row => row.api !== source.api) || /[^\x20-\x7E]/.test(code)) {
    return { error: "invalid_input" };
  }
  const policies = source.codePatterns ?? {};
  const pattern = Object.hasOwn(policies, field) ? policies[field] : "[0-9]{1,2}";
  if (!new RegExp(`^(?:${pattern})$`, "u").test(code)) {
    return { error: "invalid_input" };
  }

  const entry = catalog.entries.find(row =>
    row.processor === processor && row.api === source.api && row.field === field && row.code === code
  );
  const dataVersion = catalog.dataVersion;
  return entry ? { ...structuredClone(entry), dataVersion } : { reason: "unknown", code, dataVersion };
}
