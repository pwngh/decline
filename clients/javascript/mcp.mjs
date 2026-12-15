import {pipeline} from 'node:stream/promises';
import manifest from '../../package.json' with {type: 'json'};
import {detectAndInspect, inspect, inspectBatch, lookup} from './index.mjs';
import {transportResult} from './transport-result.mjs';
import {inspectToolSchema} from './inspect-schema.mjs';

const current = '2026-07-28';
const legacy = '2025-11-25';
const prefix = 'io.modelcontextprotocol/';
const supported = [current, legacy];
const serverInfo = {name: 'decline', version: manifest.version};
const capabilities = {tools: {}};
const publicListing = {ttlMs: 0, cacheScope: 'public'};
const string = {type: 'string', minLength: 1, maxLength: 128};
const actions = {
  lookup,
  inspect,
  inspect_batch: (args) => inspectBatch(args?.items),
  detect_and_inspect: (args) => detectAndInspect(args?.response),
};
const tools = [
  {
    name: 'lookup',
    description: 'Look up an exact processor, API, field and string code in the offline catalog. Preserve leading zeros. Omit api only when the field identifies one profile.',
    inputSchema: {
      type: 'object', additionalProperties: false, required: ['processor', 'field', 'code'],
      properties: {processor: string, api: string, field: string, code: string},
    },
  },
  {
    name: 'inspect',
    description: 'Inspect a processor response locally and return its matched and unmapped signals. Specify operation for processors with multiple bindings. Supply only relevant response fields.',
    inputSchema: inspectToolSchema(),
  },
  {
    name: 'inspect_batch',
    description: 'Inspect several requests against one catalog snapshot. Results, including item errors, keep input order.',
    inputSchema: {type: 'object', required: ['items'], additionalProperties: false,
      properties: {items: {type: 'array', items: inspectToolSchema()}}},
  },
  {
    name: 'detect_and_inspect',
    description: 'Inspect a parsed response only when one operation matches its structure. Otherwise return an explicit diagnostic.',
    inputSchema: {type: 'object', required: ['response'], additionalProperties: false,
      properties: {response: {type: 'object'}}},
  },
].map(tool => ({...tool, annotations: {readOnlyHint: true, openWorldHint: false}}));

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
  return request => {
    const id = typeof request?.id === 'string' || Number.isSafeInteger(request?.id) ?
        request.id : undefined;
    if (!record(request) || request.jsonrpc !== '2.0' || typeof request.method !== 'string' ||
        (Object.hasOwn(request, 'id') && id === undefined)) {
      return failure(id, -32600, 'Invalid request');
    }
    if (id === undefined) return; // Notifications have no response.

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

// Bound partial and oversized lines while waiting for the next stdio delimiter.
const maxBytes = 64 * 1024;
async function* frames(input) {
  let parts = [];
  let size = 0;
  for await (const chunk of input) {
    const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    let start = 0;
    while (start < bytes.length) {
      const newline = bytes.indexOf(10, start);
      const end = newline === -1 ? bytes.length : newline;
      size += end - start;
      if (size <= maxBytes) parts.push(bytes.subarray(start, end));
      if (newline === -1) break;
      yield size > maxBytes ? null : Buffer.concat(parts, size);
      parts = [];
      size = 0;
      start = end + 1;
    }
  }
}

async function* messages(input) {
  const dispatch = dispatcher();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  for await (const frame of frames(input)) {
    if (frame === null) {
      yield JSON.stringify(failure(undefined, -32600, 'Message exceeds 65536 bytes')) + '\n';
      continue;
    }
    let request;
    try {
      request = JSON.parse(decoder.decode(frame));
    } catch {
      yield JSON.stringify(failure(undefined, -32700, 'Parse error')) + '\n';
      continue;
    }
    const reply = dispatch(request);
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
