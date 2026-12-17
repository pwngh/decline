#!/usr/bin/env node
import {createInterface} from 'node:readline';
import {text} from 'node:stream/consumers';
import {pipeline} from 'node:stream/promises';
import {parseArgs} from 'node:util';
import {decide, detectAndInspect, inspect, inspectBatch, lookup} from '@pwngh/decline';
import {transportResult} from '../clients/javascript/transport-result.mjs';
import bindings from '../clients/operations.json' with {type: 'json'};

const commands = new Map([
  ['lookup', lookup],
  ['decide', (response, scope) => decide({...scope, response})],
  ['inspect', (response, scope) => inspect({...scope, response})],
  ['inspect-batch', inspectBatch],
  ['detect-and-inspect', detectAndInspect],
]);
// These read a bare gateway response, so flags name where it came from.
const scoped = ['decide', 'inspect'];

const usage = [
  'Usage: decline lookup [--ndjson]',
  '       decline decide --processor ID [--operation NAME] [--ndjson]',
  '       decline inspect --processor ID [--operation NAME] [--ndjson]',
  '       decline inspect-batch [--ndjson]',
  '       decline detect-and-inspect [--ndjson]',
  '       decline --mcp',
  '',
  'Read a JSON lookup request, inspection batch or gateway response from stdin.',
  'With --ndjson, read one JSON value per nonblank line.',
  'With --mcp, serve the lookup, decision and inspection tools over stdio.',
].join('\n');

function commandLine(args) {
  const [command, ...flags] = args;
  if (command === '--mcp' && flags.length === 0) return {command};
  if (!commands.has(command)) return;
  const options = {ndjson: {type: 'boolean'}};
  if (scoped.includes(command)) {
    options.processor = {type: 'string'};
    options.operation = {type: 'string'};
  }
  try {
    const {values, tokens} = parseArgs({args: flags, options, tokens: true});
    if (new Set(tokens.map(token => token.name)).size !== tokens.length) return;
    if (scoped.includes(command)) {
      const supported = Object.entries(bindings).some(([name, binding]) =>
        name !== 'authorizeNet.status' && binding.processor === values.processor &&
        (values.operation === undefined || name.split('.')[1] === values.operation));
      if (!supported) return;
    }
    return {command, ...values};
  } catch {
    return;
  }
}

async function* records(ndjson) {
  if (!ndjson) {
    yield {input: await text(process.stdin), label: 'input'};
    return;
  }
  const lines = createInterface({input: process.stdin, crlfDelay: Infinity});
  let number = 0;
  try {
    for await (const input of lines) {
      number++;
      if (input.trim()) yield {input, label: 'line ' + number};
    }
  } finally {
    lines.close();
  }
}

async function* results({command, ndjson, processor, operation}) {
  const scope = operation === undefined ? {processor} : {processor, operation};
  for await (const {input, label} of records(ndjson)) {
    let value;
    try {
      value = JSON.parse(input);
    } catch {
      process.exitCode = 1;
      process.stderr.write(label + ': invalid JSON\n');
      yield '{"error":"invalid_json"}\n';
      continue;
    }
    const result = commands.get(command)(value, scope);
    if (result.error) {
      process.exitCode = 1;
      process.stderr.write(label + ': ' + result.error + '\n');
    }
    yield JSON.stringify(transportResult(result)) + '\n';
  }
}

const args = process.argv.slice(2);
if (['--help', '-h'].includes(args.at(-1)) &&
    (args.length === 1 || (args.length === 2 && (commands.has(args[0]) || args[0] === '--mcp')))) {
  console.log(usage);
} else {
  const options = commandLine(args);
  if (!options) {
    process.stderr.write(usage + '\n');
    process.exitCode = 2;
  } else {
    try {
      if (options.command === '--mcp') {
        const {serveMcp} = await import('../clients/javascript/mcp.mjs');
        await serveMcp();
      } else {
        await pipeline(results(options), process.stdout);
      }
    } catch (error) {
      const closedPeer = options.command === '--mcp' && error.code === 'ERR_STREAM_PREMATURE_CLOSE';
      if (error.code !== 'EPIPE' && !closedPeer) {
        process.stderr.write('Could not complete the input or output stream.\n');
        process.exitCode = 1;
      }
    }
  }
}
