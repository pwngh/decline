const requiredKeys = ['processor', 'field', 'code'];
const allowedKeys = [...requiredKeys, 'api'];

function isLookupValue(value) {
  return typeof value === 'string' && value.length > 0 && value.length <= 128;
}

function isLookupInput(input) {
  if (input === null || typeof input !== 'object') {
    return false;
  }

  if (requiredKeys.some((key) => !Object.hasOwn(input, key))) {
    return false;
  }

  return Reflect.ownKeys(input).every(
      (key) => allowedKeys.includes(key) && isLookupValue(input[key]));
}

function inCodeRange(code, {first, last}) {
  if (code.length !== first.length || !/^[0-9]+$/u.test(code)) {
    return false;
  }
  return first <= code && code <= last;
}

function findEntry(entries, source, field, code) {
  let rangeMatch;
  for (const row of entries) {
    if (row.processor !== source.processor || row.api !== source.api ||
        row.field !== field) {
      continue;
    }

    if (row.codeRange) {
      if (inCodeRange(code, row.codeRange)) {
        rangeMatch = row;
      }
    } else if (row.code === code) {
      return row;
    }
  }
  return rangeMatch;
}

export function lookupIn(catalog, input) {
  if (!isLookupInput(input)) {
    return {error: 'invalid_input'};
  }

  const {processor, field, code} = input;
  // A getter can return a different value after the input shape was checked.
  if (!isLookupValue(code) || /[^\x20-\x7E]/u.test(code)) {
    return {error: 'invalid_input'};
  }

  const hasApi = Object.hasOwn(input, 'api');
  const candidates = catalog.processors.filter((row) =>
      row.processor === processor &&
      Object.hasOwn(row.fields, field) &&
      (!hasApi || row.api === input.api));
  if (candidates.length !== 1) {
    return {error: 'invalid_input'};
  }

  const [source] = candidates;
  const patterns = source.codePatterns ?? {};
  const pattern = Object.hasOwn(patterns, field) ?
      patterns[field] : '[0-9]{1,2}';
  if (!new RegExp(`^(?:${pattern})$`, 'u').test(code)) {
    return {error: 'invalid_input'};
  }

  const {dataVersion} = catalog;
  const entry = findEntry(catalog.entries, source, field, code);
  if (!entry) {
    return {reason: 'unknown', code, dataVersion};
  }
  return {...structuredClone(entry), code, dataVersion};
}
