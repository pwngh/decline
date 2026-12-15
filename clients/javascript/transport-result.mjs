// A syntactically valid but unmapped code can still contain a token or card number.
// Keep the original in offline clients. Omit its value in HTTP, CLI and MCP output.
export function transportResult(result) {
  if (Array.isArray(result)) return result.map(transportResult);
  if (result.reason === 'unknown' && !Object.hasOwn(result, 'sources')) {
    return {reason: 'unknown', dataVersion: result.dataVersion};
  }
  if (!result.signals) return result;
  const signals = result.signals.map(signal => ({
    ...signal, result: transportResult(signal.result),
  }));
  return {...result, signals};
}
