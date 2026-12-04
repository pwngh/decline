const keys = ["processor", "api", "field", "code"];
const required = ["processor", "field", "code"];

export function lookupIn(catalog, input) {
  if (
    !input ||
    typeof input !== "object" ||
    !required.every((key) => Object.hasOwn(input, key)) ||
    Reflect.ownKeys(input).some(
      (key) =>
        !keys.includes(key) ||
        typeof input[key] !== "string" ||
        !input[key].length ||
        input[key].length > 128
    )
  ) {
    return { error: "invalid_input" };
  }

  const { processor, field, code } = input;
  const candidates = catalog.processors.filter(
    (row) =>
      row.processor === processor &&
      Object.hasOwn(row.fields, field) &&
      (!Object.hasOwn(input, "api") || row.api === input.api)
  );
  if (candidates.length !== 1 || /[^\x20-\x7E]/.test(code)) {
    return { error: "invalid_input" };
  }
  const [source] = candidates;
  const policies = source.codePatterns ?? {};
  const pattern = Object.hasOwn(policies, field) ? policies[field] : "[0-9]{1,2}";
  if (!new RegExp(`^(?:${pattern})$`, "u").test(code)) {
    return { error: "invalid_input" };
  }

  let entry;
  for (const row of catalog.entries) {
    if (row.processor !== processor || row.api !== source.api || row.field !== field) {
      continue;
    }
    if (row.codeRange) {
      const { first, last } = row.codeRange;
      if (/^[0-9]+$/.test(code) && code.length === first.length && code >= first && code <= last) {
        entry = row;
      }
    } else if (row.code === code) {
      entry = row;
      break;
    }
  }
  const dataVersion = catalog.dataVersion;
  return entry
    ? { ...structuredClone(entry), code, dataVersion }
    : { reason: "unknown", code, dataVersion };
}
