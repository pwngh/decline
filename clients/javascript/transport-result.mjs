import {decide} from './index.mjs';

// HTTP and MCP decide on a whole response. Without one the request is invalid here,
// while the offline client would read it as a decision about a single code.
export function decideResponse(input) {
  return decide({response: undefined, ...input});
}

// A syntactically valid but unmapped code can still contain a token or card number.
// Keep the original in offline clients. Omit its value in HTTP, CLI and MCP output.
export function transportResult(result) {
  if (Array.isArray(result)) return result.map(transportResult);
  if (result.reason === 'unknown' && !Object.hasOwn(result, 'sources')) {
    return {reason: 'unknown', dataVersion: result.dataVersion};
  }
  if (result.report) return {...result, report: transportResult(result.report)};
  if (!result.signals) return result;
  const signals = result.signals.map(signal => ({
    ...signal, result: transportResult(signal.result),
  }));
  return {...result, signals};
}
