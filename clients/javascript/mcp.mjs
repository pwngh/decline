import {pipeline} from 'node:stream/promises';
import manifest from '../../package.json' with {type: 'json'};
import {detectAndInspect, inspect, inspectBatch, lookup, processors} from './index.mjs';
import {maxBatchItems} from './inspection.mjs';
import {decideResponse, transportResult} from './transport-result.mjs';
import {inspectToolSchema} from './inspect-schema.mjs';

const current = '2026-07-28';
const legacy = '2025-11-25';
const prefix = 'io.modelcontextprotocol/';
const supported = [current, legacy];
const serverInfo = {name: 'decline', version: manifest.version};
const capabilities = {tools: {}};
const publicListing = {ttlMs: 0, cacheScope: 'public'};
const string = {type: 'string', minLength: 1, maxLength: 128};
const maxBytes = 64 * 1024;
const frameLimit = `Limit the complete JSON-RPC request to ${maxBytes} UTF-8 bytes.`;
const checkSignals = 'Read every signals[].result.baseAction, even if primary is null. ' +
  'Honor stop and stop_recurring on secondary signals within their scope.';
const checkStops = 'Honor every stops[].action within its scope, even if primaryDecision is null. ' +
  'An empty list never authorizes a retry. Check report.signals[].result for pause_customer_transfers and cardStatus retire.';
const guidance = {lookup: '', decide: checkStops};
const actions = {
  lookup: lookupWithHints,
  decide: decideResponse,
  inspect,
  inspect_batch: (args) => inspectBatch(args?.items),
  detect_and_inspect: (args) => detectAndInspect(args?.response),
};
const tools = [
  {
    name: 'lookup',
    description: 'Look up an exact processor, field and string code. Preserve leading zeros. ' +
      'Omit api only when the field selects one profile. Use choices to correct a field or select an API.',
    inputSchema: {
      type: 'object', additionalProperties: false, required: ['processor', 'field', 'code'],
      properties: {processor: string, api: string, field: string, code: string},
    },
  },
  {
    name: 'decide',
    description: 'Get the suggested next step for a processor response. Return primaryDecision, then every explicit stop, then the full inspection as report. Specify operation for processors with multiple bindings. Supply only relevant response fields, but keep the fields that identify the response, such as object, type, status, outcome and payment_method_details with its card key.',
    inputSchema: inspectToolSchema(),
  },
  {
    name: 'inspect',
    description: 'Inspect a processor response locally and return its matched and unmapped signals. Specify operation for processors with multiple bindings. Supply only relevant response fields, but keep the fields that identify the response, such as object, type, status, outcome and payment_method_details with its card key.',
    inputSchema: inspectToolSchema(),
  },
  {
    name: 'inspect_batch',
    description: `Inspect up to ${maxBatchItems} requests in order. Split batches to fit the byte limit.`,
    inputSchema: {type: 'object', required: ['items'], additionalProperties: false,
      properties: {items: {type: 'array', maxItems: maxBatchItems, items: inspectToolSchema()}}},
  },
  {
    name: 'detect_and_inspect',
    description: 'Inspect a parsed response only when one operation matches its structure. Otherwise return an explicit diagnostic.',
    inputSchema: {type: 'object', required: ['response'], additionalProperties: false,
      properties: {response: {type: 'object'}}},
  },
].map(tool => ({
  ...tool,
  description: [tool.description, guidance[tool.name] ?? checkSignals,
    'Unmapped results omit the code.', frameLimit].filter(Boolean).join(' '),
  annotations: {readOnlyHint: true, openWorldHint: false},
}));

function lookupWithHints(args) {
  const result = lookup(args);
  if (result.error !== 'invalid_input' || typeof args?.processor !== 'string') return result;
  const profiles = processors();
  if (!Array.isArray(profiles)) return result;
  const scoped = profiles.filter(profile => profile.processor === args.processor &&
    (args.api === undefined || profile.api === args.api));
  const matches = scoped.filter(profile => typeof args.field === 'string' && Object.hasOwn(profile.fields, args.field));
  if (!scoped.length || matches.length === 1) return result;
  // Only return names from the catalog. A guessed field or API may contain customer data.
  const choices = (matches.length ? matches : scoped).map(({api, fields}) => ({api, fields: Object.keys(fields)}));
  return {...result, choices};
}

function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function identity(value) {
  return record(value) && typeof value.name === 'string' && typeof value.version === 'string';
}

function failure(id, code, message, data) {
  return {jsonrpc: '2.0', id, error: {code, message, data}};
}

function toolResult(name, args) {
  const result = transportResult(actions[name](args));
  const value = Array.isArray(result) ? {results: result} : result;
  return {
    content: [{type: 'text', text: JSON.stringify(value)}],
    structuredContent: value,
    isError: Boolean(value.error),
  };
}

// Only the 2025 handshake carries state. Modern requests stand on their own.
function dispatcher() {
  let initialized = false;
  return (request, oversized) => {
    const id = typeof request?.id === 'string' || Number.isSafeInteger(request?.id) ?
        request.id : undefined;
    if (!record(request) || request.jsonrpc !== '2.0' || typeof request.method !== 'string' ||
        (Object.hasOwn(request, 'id') && id === undefined)) {
      return failure(oversized ? undefined : id, -32600, 'Invalid request');
    }
    if (id === undefined) return; // Notifications have no response.
    if (oversized) return failure(id, -32600, frameLimit + ' Split batches or send fewer fields.');

    const {method, params = {}} = request;
    const invalid = () => failure(id, -32602, 'Invalid params');
    if (!record(params) || (params._meta !== undefined && !record(params._meta))) return invalid();
    const version = params._meta?.[prefix + 'protocolVersion'];
    if (version !== undefined) {
      if (typeof version !== 'string') return invalid();
      if (version !== current) {
        return failure(id, -32022, 'Unsupported protocol version', {supported, requested: version});
      }
      const client = params._meta[prefix + 'clientInfo'];
      if (!record(params._meta[prefix + 'clientCapabilities']) ||
          (client !== undefined && !identity(client))) return invalid();
    }

    let result;
    if (version === undefined && method === 'initialize') {
      if (initialized || typeof params.protocolVersion !== 'string' || !record(params.capabilities) ||
          !identity(params.clientInfo)) {
        return invalid();
      }
      initialized = true;
      result = {protocolVersion: legacy, capabilities, serverInfo};
    } else if (version === current && method === 'server/discover') {
      result = {supportedVersions: supported, capabilities, ...publicListing};
    } else if (version === undefined && method === 'ping') {
      result = {};
    } else if (!version && !initialized) {
      return invalid();
    } else if (method === 'tools/list') {
      if (params.cursor !== undefined) return invalid();
      result = version === current ? {tools, ...publicListing} : {tools};
    } else if (method === 'tools/call') {
      if (version === current && (Object.hasOwn(params, 'requestState') || Object.hasOwn(params, 'inputResponses'))) {
        return invalid();
      }
      if (typeof params.name !== 'string' ||
          (params.arguments !== undefined && !record(params.arguments))) return invalid();
      if (!tools.some(tool => tool.name === params.name)) return failure(id, -32602, 'Unknown tool');
      try {
        result = toolResult(params.name, params.arguments);
      } catch {
        return failure(id, -32603, 'Tool execution failed');
      }
    } else {
      return failure(id, -32601, 'Method not found');
    }
    if (version === current) {
      result = {...result, resultType: 'complete', _meta: {[prefix + 'serverInfo']: serverInfo}};
    }
    return {jsonrpc: '2.0', id, result};
  };
}

// An SDK may put the id after a very large params object. For rejected frames only,
// keep the outer JSON object and replace nested containers with {} or [] in place.
// Only use this projection to reject a request or ignore a notification.
function envelopeWriter(buffer) {
  const closers = [];
  let size = 0;
  let quoted = false;
  let escaped = false;
  return bytes => {
    for (const byte of bytes) {
      const char = String.fromCharCode(byte);
      if (!quoted && (char === '}' || char === ']') && closers.pop() !== char) return -1;
      if (closers.length < 2) {
        const space = !quoted && (char === ' ' || char === '\t' || char === '\r');
        if (space && (!size || buffer[size - 1] === 32)) continue;
        if (size === buffer.length) return -1;
        buffer[size++] = space ? 32 : byte;
      }
      if (escaped) escaped = false;
      else if (quoted && char === '\\') escaped = true;
      else if (char === '"') quoted = !quoted;
      else if (!quoted && (char === '{' || char === '[')) {
        if (closers.length === maxBytes) return -1;
        closers.push(char === '{' ? '}' : ']');
      }
    }
    return size;
  };
}

async function* frames(input) {
  const buffer = Buffer.alloc(maxBytes);
  let compact;
  let size = 0;
  for await (const chunk of input) {
    const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    let start = 0;
    while (start < bytes.length) {
      const newline = bytes.indexOf(10, start);
      const end = newline === -1 ? bytes.length : newline;
      const part = bytes.subarray(start, end);
      if (!compact && size + part.length > maxBytes) {
        compact = envelopeWriter(buffer);
        size = compact(buffer.subarray(0, size));
      }
      // Discard through LF if even the envelope exceeds the recovery budget.
      if (size >= 0) size = compact ? compact(part) : size + part.copy(buffer, size);
      if (newline === -1) break;
      yield {bytes: buffer.subarray(0, Math.max(0, size)), oversized: Boolean(compact)};
      compact = undefined;
      size = 0;
      start = end + 1;
    }
  }
}

async function* messages(input) {
  const dispatch = dispatcher();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  for await (const {bytes, oversized} of frames(input)) {
    let request;
    try {
      request = JSON.parse(decoder.decode(bytes));
    } catch {
      const error = oversized ? failure(undefined, -32600, frameLimit) : failure(undefined, -32700, 'Parse error');
      yield JSON.stringify(error) + '\n';
      continue;
    }
    const reply = dispatch(request, oversized);
    if (reply) yield JSON.stringify(reply) + '\n';
  }
}

export async function serveMcp(input = process.stdin, output = process.stdout) {
  // A closed client can leave our generator waiting for its next stdin frame.
  const stop = () => input.destroy();
  output.once('close', stop);
  output.once('error', stop);
  try {
    await pipeline(input, messages, output);
  } finally {
    output.off('close', stop);
    output.off('error', stop);
  }
}
