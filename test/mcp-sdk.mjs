// Run via test/mcp-sdk.sh. The SDKs resolve from its temporary installation.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {Client} from '@modelcontextprotocol/client';
import {StdioClientTransport} from '@modelcontextprotocol/client/stdio';
import {Client as LegacyClient} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport as LegacyTransport} from '@modelcontextprotocol/sdk/client/stdio.js';

const app = process.argv[2];
const installed = createRequire(resolve(app, 'package.json')).resolve('@pwngh/decline');
const {decide, lookup, inspect, inspectBatch, detectAndInspect} = await import(pathToFileURL(installed));
const command = {cwd: app, command: resolve(app, 'node_modules/.bin/decline'), args: ['--mcp'], stderr: 'pipe'};
const identity = {name: 'decline-interop-test', version: '1'};
const hold = {processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode', code: '4'};
const response = {
  processor: 'authorize.net', operation: 'transaction',
  response: {transactionResponse: {responseCode: '4', avsResultCode: 'N'}, unused: 'private-test-marker'},
};

const peers = [
  {
    version: '2026-07-28', client: new Client(identity, {versionNegotiation: {mode: 'auto'}}),
    transport: new StdioClientTransport(command),
  },
  {
    version: '2025-11-25', client: new LegacyClient(identity), transport: new LegacyTransport(command),
  },
];
for (const {version, client, transport} of peers) {
  let legacyVersion;
  if (client instanceof LegacyClient) {
    // v1 exposes the negotiated revision through its transport hook.
    transport.setProtocolVersion = negotiated => { legacyVersion = negotiated; };
  }
  let stderr = '';
  transport.stderr.on('data', chunk => { stderr += chunk; });
  try {
    await client.connect(transport);
    if (client instanceof LegacyClient) {
      assert.equal(legacyVersion, version);
      await client.ping();
    } else {
      assert.equal(client.getProtocolEra(), 'modern');
      assert.equal(client.getNegotiatedProtocolVersion(), version);
      assert.ok((await client.discover()).supportedVersions.includes(version));
    }
    assert.equal(client.getServerVersion().name, 'decline');
    const {tools} = await client.listTools();
    assert.deepEqual(tools.map(tool => tool.name), ['lookup', 'decide', 'inspect', 'inspect_batch', 'detect_and_inspect']);
    for (const tool of tools) assert.equal(tool.annotations.readOnlyHint, true);
    const {inputSchema: schema} = tools.find(tool => tool.name === 'inspect');
    assert.deepEqual(tools.find(tool => tool.name === 'decide').inputSchema, schema);
    assert.equal(schema.type, 'object');
    assert.deepEqual(Object.keys(schema.properties), ['processor', 'operation', 'response']);
    for (const key of ['oneOf', 'allOf', 'anyOf']) assert.ok(!Object.hasOwn(schema, key));
    assert.deepEqual(schema.required, ['processor', 'response']);
    assert.equal(schema.additionalProperties, false);
    const {processor, operation, response: body} = schema.properties;
    assert.ok(processor.enum.includes('elavon') && processor.enum.includes('authorize.net'));
    assert.ok(operation.enum.includes('sale') && operation.enum.includes('getTransactionDetails'));
    assert.match(operation.description, /authorize\.net \(transaction, getTransactionDetails, acceptJs\)/u);
    assert.deepEqual(body.type, ['object', 'string']);
    assert.match(body.description, /Elavon requires original Converge XML/u);
    assert.match(body.description, /"returnCode":"R01"/u);
    // Both SDKs put the id after params. An uncorrelated error would leave callTool waiting.
    const oversized = {name: 'inspect_batch', arguments: {items: Array(600).fill(response)}};
    const options = {timeout: 5000};
    const rejected = client instanceof LegacyClient ?
        client.callTool(oversized, undefined, options) : client.callTool(oversized, options);
    await assert.rejects(rejected, {code: -32600, message: /65536 UTF-8 bytes/u});
    const cases = [
      ['lookup', hold], ['lookup', {...hold, code: 4}],
      ['lookup', {processor: 'stripe', field: 'decline_code', code: 'lost_card'}, {
        error: 'invalid_input', choices: [{api: 'v1', fields: ['error.decline_code', 'error.type', 'error.code', 'error.advice_code']}],
      }],
      ['lookup', {processor: 'braintree', field: 'processorResponseCode', code: '2001'}],
      ['decide', {processor: 'braintree', response: {processorResponseCode: '2001', merchantAdviceCode: '21'}}],
      ['decide', {processor: 'authorize.net', response: {}}],
      ['inspect', {processor: 'braintree', response: {processorResponseCode: '2001', merchantAdviceCode: '21'}}],
      ['lookup', {...hold, code: '04'}, {reason: 'unknown', dataVersion: lookup(hold).dataVersion}],
      ['inspect_batch', {items: [response]}],
      ['detect_and_inspect', {response: {transactionResponse: {responseCode: '4'}}}],
      ['inspect', response], ['inspect', {processor: 'authorize.net', response: {}}],
      ['inspect', {processor: 'elavon', response: '<txn><ssl_result>0</ssl_result><ssl_result_message>PARTIAL APPROVAL</ssl_result_message></txn>'}],
      ['inspect', {processor: 'elavon', response: {ssl_result: '0'}}],
      ['inspect', {processor: 'nacha', response: {returnCode: 'R01'}}],
      ['inspect', {processor: 'nacha', response: 'R01'}],
    ];
    for (const [name, args, expectedResult] of cases) {
      const expected = expectedResult ?? {
        lookup, decide, inspect,
        inspect_batch: ({items}) => ({results: inspectBatch(items)}),
        detect_and_inspect: ({response}) => detectAndInspect(response),
      }[name](args);
      const result = await client.callTool({name, arguments: args});
      assert.deepEqual(result.structuredContent, expected);
      assert.deepEqual(JSON.parse(result.content[0].text), expected);
      assert.equal(result.isError, Boolean(expected.error));
      const value = result.structuredContent;
      if (args.processor === 'braintree' && name === 'lookup') {
        assert.equal(value.reason, 'insufficient_funds');
        assert.equal(value.baseAction, 'contact_customer');
        assert.ok(value.sources.length);
      }
      if (args.processor === 'braintree' && name === 'decide') {
        assert.equal(value.primaryDecision.action, 'contact_customer');
        assert.deepEqual(value.stops, [{signalIndex: 1, action: 'stop_recurring'}]);
      }
      if (args.processor === 'braintree' && name === 'inspect') {
        assert.equal(value.primary.baseAction, 'contact_customer');
        const advice = value.signals.find(signal => signal.field === 'merchantAdviceCode');
        assert.equal(advice.result.baseAction, 'stop_recurring');
      }
      if (args === response) {
        assert.equal(value.primary.reason, 'held_for_review');
        assert.equal(value.primary.baseAction, 'check_status_first');
        assert.ok(value.signals.some(signal => signal.result.reason === 'avs_mismatch'));
      }
      if (args === response || (args.processor === 'braintree' && name === 'inspect')) {
        for (const signal of value.signals) {
          assert.ok(signal.result.sources.length);
          assert.equal(signal.result.dataVersion, client.getServerVersion().version);
        }
      }
      if (args.processor === 'elavon') {
        if (typeof args.response === 'string') assert.equal(result.structuredContent.primary.reason, 'partial_approval');
        else assert.deepEqual(result.structuredContent, {error: 'invalid_input'});
      }
      assert.ok(!JSON.stringify(result).includes('private-test-marker'));
    }
    console.log(version + ' completed discovery or initialization, list, lookup and all inspection tools');
  } finally {
    await client.close();
  }
  assert.equal(stderr, '');
}
