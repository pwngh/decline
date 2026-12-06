#!/usr/bin/env node
import {createInterface} from 'node:readline';
import {text} from 'node:stream/consumers';
import {pipeline} from 'node:stream/promises';
import {parseArgs} from 'node:util';
import {inspect, lookup} from '@pwngh/decline';
import bindings from '../clients/operations.json' with {type: 'json'};

const usage = [
  'Usage: decline lookup [--ndjson]',
  '       decline inspect --processor ID [--operation NAME] [--ndjson]',
  '       decline --mcp',
  '',
  'Read a JSON lookup request or gateway response from stdin.',
  'With --ndjson, read one JSON value per nonblank line.',
  'With --mcp, serve the lookup and inspect tools over stdio.',
].join('\n');

function commandLine(args) {
  const [command, ...flags] = args;
  if (command === '--mcp' && flags.length === 0) return {command};
  if (command !== 'lookup' && command !== 'inspect') return;
  const options = {ndjson: {type: 'boolean'}};
  if (command === 'inspect') {
    options.processor = {type: 'string'};
    options.operation = {type: 'string'};
  }
  try {
    const {values, tokens} = parseArgs({args: flags, options, tokens: true});
    if (new Set(tokens.map(token => token.name)).size !== tokens.length) return;
    if (command === 'inspect') {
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
    const result = command === 'lookup' ? lookup(value) : inspect({...scope, response: value});
    if (result.error) {
      process.exitCode = 1;
      process.stderr.write(label + ': ' + result.error + '\n');
    }
    yield JSON.stringify(result) + '\n';
  }
}

const args = process.argv.slice(2);
if (['--help', '-h'].includes(args.at(-1)) &&
    (args.length === 1 || (args.length === 2 && ['lookup', 'inspect', '--mcp'].includes(args[0])))) {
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
