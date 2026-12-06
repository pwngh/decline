import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { inspect } from "@pwngh/decline";

const files = JSON.parse(readFileSync(new URL("../examples/providers.json", import.meta.url)));
const fixtures = JSON.parse(readFileSync(new URL("provider-responses.json", import.meta.url)));
const bindings = JSON.parse(readFileSync(new URL("../clients/operations.json", import.meta.url)));

for (const [processor, file] of Object.entries(files)) {
  if (!file.startsWith("js/") || processor === "iso8583") continue;
  test(processor + " preserves cited signals and handles unsuccessful exchanges", async () => {
    const mod = await import("../examples/" + file);
    const Client = Object.entries(mod).find(([key]) => key.endsWith("Client"))[1];
    const fixture = fixtures.find(f => f.lookup && bindings[f.provider + "." + f.method]?.processor === processor);
    const body = typeof fixture.body === "string" ? JSON.parse(fixture.body) : fixture.body;
    const expected = inspect({ processor, operation: fixture.method, response: body });
    const result = mod.normalize(body);
    assert.deepEqual(result.signals, expected.signals);
    assert.equal(result.reason, expected.primary?.reason ?? null);
    assert.deepEqual(result.sources, expected.primary?.sources ?? []);
    for (const status of [200, 422]) {
      let count = 0;
      const client = new Client({ baseUrl: "https://gateway.invalid/api/", transport: async (_, options) => {
        assert.equal(options.redirect, "error");
        count++;
        return new Response(JSON.stringify(body), {status});
      } });
      const method = Object.getOwnPropertyNames(Client.prototype)[1];
      const received = await client[method]({ amount: 1 });
      assert.equal(count, 1);
      assert.deepEqual(received.signals, expected.signals);
      if (status === 422) assert.equal(received.ok, false);
    }
    assert.equal(mod.normalize(null).ok, false);
    assert.equal(mod.normalize({future_field:"future"}).ok, false);
  });
}
