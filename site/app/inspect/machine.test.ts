// The inspector's reducer, row by row (section 4.2 of the homepage inspector spec), over views the
// library makes from the repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import { createEngine } from "./engine.ts";
import { initial, READING, reduce, type Effect, type Event, type State } from "./machine.ts";
import { inspectText, loadRow } from "./run.ts";
import type { BatchView, Example, InspectorView, MessageView, Part } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));
const read = (text: string, operation = "", close = false) => inspectText(engine, { text, operation, close });

const BRAINTREE = JSON.stringify({ processorResponseCode: "2001", merchantAdviceCode: "21" }, null, 2);
const AUTHORIZE = JSON.stringify({ transactionResponse: { responseCode: "4", avsResultCode: "N" } }, null, 2);
const STRIPE = JSON.stringify({ error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds" } });

function example(id: string, text: string, operation: string): Example {
  const view = read(text, operation);
  assert.equal(view.kind, "decision");
  return { id, label: id, text, operation, view: view as Example["view"] };
}

const EXAMPLES = [example("Braintree", BRAINTREE, "braintree transaction"), example("Authorize.net", AUTHORIZE, "authorize.net transaction")];
const CATALOG_FAILED: MessageView = {
  kind: "message",
  text: "The catalog could not be loaded. Check your connection and try again.",
  reason: "catalog",
  retry: true,
};
const OFFLINE: MessageView = { kind: "message", text: "You are offline. The catalog loads when you reconnect.", reason: "offline", retry: true };

/** The state after each event in turn, with every effect they asked for. */
function after(state: State, ...events: Event[]) {
  const effects: Effect[] = [];
  for (const event of events) {
    const next = reduce(state, event);
    state = next.state;
    effects.push(...next.effects);
  }
  return { state, effects };
}

const submits = (effects: Effect[]) => effects.flatMap((effect) => (effect.type === "submit" ? [effect] : []));
const has = (effects: Effect[], type: Effect["type"]) => effects.some((effect) => effect.type === type);
/** The result of the latest submission. */
const answer = (state: State, view: InspectorView): Event => ({ type: "result", ticket: state.ticket, view });

/** The homepage after a paste of `text`, read and settled. */
function settledOn(text: string, operation = "") {
  const pasted = after(initial(EXAMPLES), { type: "input", text, cause: "paste" });
  return after(pasted.state, answer(pasted.state, read(text, operation))).state;
}

describe("the first state", () => {
  test("shows the first example as built, and says nothing", () => {
    const state = initial(EXAMPLES);
    assert.deepEqual(state.phase, { name: "example", index: 0 });
    assert.equal(state.text, BRAINTREE);
    assert.deepEqual(state.ui, { operation: "braintree transaction", chosen: false });
    assert.equal(state.view?.kind === "decision" && state.view.found, "example");
    assert.deepEqual(state.status, { text: "", quiet: true });
  });

  test("is empty in the dialog, which has no examples", () => {
    const state = initial([]);
    assert.deepEqual(state.phase, { name: "empty" });
    assert.equal(state.view, null);
  });
});

describe("R1 and R9: an example", () => {
  test("shows its view at once, announces it quietly and comes into view", () => {
    const start = settledOn(STRIPE);
    const { state, effects } = after(start, { type: "example", index: 1 });
    assert.deepEqual(state.phase, { name: "example", index: 1 });
    assert.equal(state.text, AUTHORIZE);
    assert.deepEqual(state.ui, { operation: "authorize.net transaction", chosen: false });
    assert.deepEqual(state.status, { text: "Example: Held for review", quiet: true });
    assert.equal(state.ticket, start.ticket + 1);
    assert.ok(has(effects, "reveal"));
    assert.ok(!has(effects, "submit"));
  });

  test("drops a read under way", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const { state } = after(pasted, { type: "example", index: 1 }, answer(pasted, read(STRIPE)));
    assert.deepEqual(state.phase, { name: "example", index: 1 });
    assert.equal(state.view?.kind === "decision" && state.view.provider.name, "Authorize.net");
  });
});

describe("R2 to R4: typing", () => {
  test("R2: emptying the box empties the result and drops what was pending", () => {
    const { state, effects } = after(settledOn(STRIPE), { type: "input", text: "  ", cause: "type" });
    assert.deepEqual(state.phase, { name: "empty" });
    assert.equal(state.view, null);
    assert.deepEqual(state.status, { text: "", quiet: true });
    assert.ok(effects.some((effect) => effect.type === "cancel" && effect.name === "debounce"));
  });

  test("R3: text waits for typing to pause, the last result stays, and an example's operation goes", () => {
    const start = initial(EXAMPLES);
    const { state, effects } = after(start, { type: "input", text: "2001", cause: "type" });
    assert.deepEqual(state.phase, { name: "typing" });
    assert.equal(state.ui.operation, "");
    assert.equal(state.view, start.view);
    assert.equal(state.ticket, start.ticket);
    assert.deepEqual(effects, [{ type: "timer", name: "debounce", ms: 350 }]);
  });

  test("R3: a chosen operation stays for new text", () => {
    const chosen = after(settledOn(STRIPE), { type: "operation", value: "stripe error" }).state;
    const { state } = after(chosen, { type: "input", text: `${STRIPE} `, cause: "type" });
    assert.deepEqual(state.ui, { operation: "stripe error", chosen: true });
  });

  test("R4: typing during a read drops that read", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const { state } = after(pasted, { type: "input", text: "2001", cause: "type" }, answer(pasted, read(STRIPE)));
    assert.deepEqual(state.phase, { name: "typing" });
    assert.equal(state.ticket, pasted.ticket + 1);
    assert.equal(state.commit, null);
  });

  test("R4: Format and Minify wait like typing, drop a read under way, and never scroll", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const formatted = JSON.stringify(JSON.parse(STRIPE), null, 2);
    const { state, effects } = after(pasted, { type: "input", text: formatted, cause: "format" });
    assert.deepEqual(state.phase, { name: "typing" });
    assert.equal(state.text, formatted);
    assert.equal(state.ticket, pasted.ticket + 1);
    assert.equal(state.commit, null);
    assert.deepEqual(effects, [{ type: "cancel", name: "slow" }, { type: "timer", name: "debounce", ms: 350 }]);
    const paused = after(state, { type: "debounced" });
    assert.deepEqual(paused.state.phase, { name: "reading", cause: "type", slow: false });
    assert.equal(paused.state.commit, null);
    assert.ok(!has(paused.effects, "reveal"));
  });
});

describe("R5: a paste", () => {
  test("is read at once, and its result is owed a reveal", () => {
    const { state, effects } = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" });
    assert.deepEqual(state.phase, { name: "reading", cause: "paste", slow: false });
    assert.deepEqual(state.commit, { ticket: state.ticket, cause: "paste" });
    assert.deepEqual(submits(effects), [{ type: "submit", ticket: 1, fields: { text: STRIPE, operation: "", ticket: "1" } }]);
    assert.ok(effects.some((effect) => effect.type === "timer" && effect.name === "slow" && effect.ms === 400));
    assert.deepEqual(state.lastSubmit, { text: STRIPE, operation: "", ticket: "1" });
  });

  test("so is a file dropped on the card or opened with Open file…", () => {
    for (const cause of ["drop", "file"] as const) {
      const { state, effects } = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause });
      assert.deepEqual(state.phase, { name: "reading", cause, slow: false });
      assert.deepEqual(state.commit, { ticket: state.ticket, cause });
      assert.deepEqual(submits(effects), [{ type: "submit", ticket: 1, fields: { text: STRIPE, operation: "", ticket: "1" } }]);
    }
  });
});

describe("R6 to R8: choices during a read", () => {
  const pasted = () => after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;

  test("R6: an operation replaces the read, and only its result shows", () => {
    const start = pasted();
    const chosen = after(start, { type: "operation", value: "stripe error" });
    assert.deepEqual(submits(chosen.effects)[0]?.fields, { text: STRIPE, operation: "stripe error", ticket: "2" });
    assert.deepEqual(chosen.state.commit, { ticket: 2, cause: "operation" });
    const late = after(chosen.state, answer(start, read(STRIPE)));
    assert.equal(late.state, chosen.state);
    const { state, effects } = after(chosen.state, answer(chosen.state, read(STRIPE, "stripe error")));
    assert.equal(state.view?.kind === "decision" && state.view.found, "chosen");
    assert.deepEqual(state.ui, { operation: "stripe error", chosen: true });
    assert.ok(has(effects, "reveal"));
  });

  test("R7: a pick replaces a read of the same text, and never one of newer text", () => {
    const listed = settledOn("2001");
    const again = after(listed, { type: "inspect", key: true }).state;
    const { effects } = after(again, { type: "pick", id: "row" });
    assert.deepEqual(submits(effects)[0]?.fields, { text: "", operation: "", pick: "row", ticket: String(again.ticket + 1) });
    for (const event of [{ type: "input", text: STRIPE, cause: "paste" }, { type: "operation", value: "stripe error" }] as const) {
      const newer = after(listed, event).state;
      assert.equal(newer.view?.kind, "matches");
      const late = after(newer, { type: "pick", id: "row" });
      assert.equal(late.state, newer);
      assert.deepEqual(late.effects, []);
    }
  });

  test("R8: Inspect sends the current text again", () => {
    const start = pasted();
    const { state, effects } = after(start, { type: "inspect", key: true });
    assert.deepEqual(submits(effects)[0]?.fields, { text: STRIPE, operation: "", ticket: "2" });
    assert.deepEqual(state.commit, { ticket: 2, cause: "inspect-key" });
  });
});

describe("R10 and R11: typing pauses", () => {
  test("R10: text back to what the result was read from is not read again", () => {
    const start = settledOn(STRIPE);
    const { state, effects } = after(start, { type: "input", text: `${STRIPE}x`, cause: "type" }, { type: "input", text: STRIPE, cause: "type" }, { type: "debounced" });
    assert.deepEqual(state.phase, { name: "settled", cause: "type" });
    assert.deepEqual(submits(effects), []);
  });

  test("R11: other text is read, and typing never scrolls or moves focus", () => {
    const { state, effects } = after(initial(EXAMPLES), { type: "input", text: "2001", cause: "type" }, { type: "debounced" });
    assert.deepEqual(state.phase, { name: "reading", cause: "type", slow: false });
    assert.equal(state.commit, null);
    assert.equal(submits(effects).length, 1);
    const settled = after(state, answer(state, read("2001")));
    assert.ok(!has(settled.effects, "reveal") && !has(settled.effects, "focus"));
    assert.deepEqual(settled.state.status, { text: "3 matching fields. Choose one.", quiet: true });
  });
});

describe("R12 to R14: Inspect and the menu", () => {
  test("R12: Inspect on an empty box asks the reading code, which says what to do", () => {
    const cleared = after(initial(EXAMPLES), { type: "clear" }).state;
    const { state, effects } = after(cleared, { type: "inspect", key: false });
    assert.deepEqual(submits(effects)[0]?.fields.text, "");
    const { state: shown } = after(state, answer(state, read("")));
    assert.deepEqual(shown.status, { text: "Paste a response or type a code.", quiet: false });
  });

  test("R13: Inspect on an example reads it with the example's operation, then focuses the receipt", () => {
    const start = initial(EXAMPLES);
    const { state, effects } = after(start, { type: "inspect", key: false });
    assert.deepEqual(submits(effects)[0]?.fields, { text: BRAINTREE, operation: "braintree transaction", ticket: "1" });
    const shown = after(state, answer(state, read(BRAINTREE, "braintree transaction")));
    assert.deepEqual(
      shown.effects.filter((effect) => effect.type === "reveal" || effect.type === "focus"),
      [{ type: "reveal" }, { type: "focus", to: "receipt" }],
    );
    assert.deepEqual(shown.state.status, { text: "Insufficient funds · Stop recurring 21", quiet: true });
  });

  test("R13: Inspect on matches focuses the first one; the shortcut leaves focus in the box", () => {
    const typed = after(initial(EXAMPLES), { type: "input", text: "2001", cause: "type" }).state;
    const button = after(typed, { type: "inspect", key: false });
    const listed = after(button.state, answer(button.state, read("2001")));
    assert.ok(listed.effects.some((effect) => effect.type === "focus" && effect.to === "first-match"));
    const key = after(typed, { type: "inspect", key: true });
    const keyed = after(key.state, answer(key.state, read("2001")));
    assert.ok(has(keyed.effects, "reveal") && !has(keyed.effects, "focus"));
  });

  test("R13: Inspect on JSON that does not parse focuses what can be done about it, when there is something", () => {
    for (const [text, focus] of [
      ['{"a": "b" "c": 1}', true],
      [STRIPE.slice(0, -2), true],
      ["{", false],
    ] as const) {
      const typed = after(initial(EXAMPLES), { type: "input", text, cause: "type" }).state;
      const button = after(typed, { type: "inspect", key: false });
      const shown = after(button.state, answer(button.state, read(text)));
      assert.equal(shown.state.view?.kind, "invalid");
      assert.equal(shown.effects.some((effect) => effect.type === "focus" && effect.to === "first-action"), focus, text);
    }
  });

  test("R14: an operation chosen for a settled result reads it again", () => {
    const { state, effects } = after(settledOn(STRIPE), { type: "operation", value: "stripe error" });
    assert.deepEqual(state.phase, { name: "reading", cause: "operation", slow: false });
    assert.deepEqual(submits(effects)[0]?.fields.operation, "stripe error");
  });
});

describe("R9 and R15: a row loaded from search or Side by side", () => {
  const ROW = "code:braintree:node:processorResponseCode:2001";
  const PAYFLOW = "code:paypal:payflow-gateway:RESULT:126";

  test("R15: puts a response that reproduces the row in the box, without reading it again, and focuses the receipt", () => {
    const start = settledOn(STRIPE);
    const loading = after(start, { type: "load", id: ROW, from: "palette" });
    assert.deepEqual(loading.state.phase, { name: "reading", cause: "load", slow: false });
    assert.deepEqual(submits(loading.effects)[0]?.fields, { text: "", operation: "", load: ROW, ticket: String(start.ticket + 1) });
    assert.equal(loading.state.text, STRIPE);
    const { state, effects } = after(loading.state, answer(loading.state, loadRow(engine, ROW)));
    const text = JSON.stringify({ processorResponseCode: "2001" }, null, 2);
    assert.equal(state.text, text);
    assert.deepEqual(state.ui, { operation: "braintree transaction", chosen: false });
    assert.deepEqual(state.read, { text, operation: "braintree transaction" });
    assert.deepEqual(state.status, { text: "Loaded Braintree processorResponseCode 2001. Insufficient funds", quiet: true });
    assert.ok(has(effects, "reveal") && !has(effects, "submit"));
    assert.ok(effects.some((effect) => effect.type === "focus" && effect.to === "receipt"));
    // The pause after the text is put in the box reads nothing.
    assert.equal(after(state, { type: "debounced" }).effects.length, 0);
  });

  test("R15: a row no response reproduces is its field's decision, with its code in the box", () => {
    const loading = after(initial(EXAMPLES), { type: "load", id: PAYFLOW, from: "pair" }).state;
    const { state } = after(loading, answer(loading, loadRow(engine, PAYFLOW)));
    assert.equal(state.text, "126");
    assert.deepEqual(state.ui, { operation: "", chosen: false });
    assert.equal(state.status.text, "Loaded PayPal RESULT 126. Held for review");
    assert.equal(state.view?.kind === "decision" && state.view.found, "load");
  });

  test("R9: a load drops a read under way", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const loading = after(pasted, { type: "load", id: ROW, from: "palette" }).state;
    assert.equal(after(loading, answer(pasted, read(STRIPE))).state.phase.name, "reading");
  });

  test("R24: a load that failed to load is tried again as a load", () => {
    const loading = after(initial(EXAMPLES), { type: "load", id: ROW, from: "palette" }).state;
    const failed = after(loading, answer(loading, CATALOG_FAILED)).state;
    const { effects } = after(failed, { type: "retry" });
    assert.equal(submits(effects)[0]?.fields.load, ROW);
  });
});

describe("R15: a receipt's link", () => {
  const LINK = `receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&f=merchantAdviceCode:21&t=json&c=${engine.catalog.dataVersion}`;
  const linked = () => inspectText(engine, { text: "", operation: "", link: LINK });

  test("is read from any state, and its codes go into the box without a second read", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const reading = after(pasted, { type: "link", link: LINK });
    assert.ok(reading.state.ticket > pasted.ticket);
    assert.deepEqual(submits(reading.effects)[0]?.fields, { text: "", operation: "", link: LINK, ticket: String(reading.state.ticket) });
    assert.deepEqual(reading.state.commit, { ticket: reading.state.ticket, cause: "link" });
    // The paste's own result comes too late to show.
    assert.equal(after(reading.state, answer(pasted, read(STRIPE))).state, reading.state);
    const { state, effects } = after(reading.state, answer(reading.state, linked()));
    assert.equal(state.text, BRAINTREE);
    assert.deepEqual(state.ui, { operation: "braintree transaction", chosen: false });
    assert.deepEqual(state.read, { text: BRAINTREE, operation: "braintree transaction" });
    assert.deepEqual(state.status, { text: "Shared link. Insufficient funds · Stop recurring 21", quiet: true });
    assert.ok(has(effects, "reveal"));
    assert.deepEqual(effects.find((effect) => effect.type === "focus"), { type: "focus", to: "receipt" });
    assert.equal(submits(effects).length, 0);
  });

  test("to several rows lists them, and reads the first", () => {
    const rows = "receipt=1&p=braintree&a=node&r=processorResponseCode:2001&r=merchantAdviceCode:21";
    const reading = after(initial(EXAMPLES), { type: "link", link: rows }).state;
    const list = inspectText(engine, { text: "", operation: "", link: rows });
    assert.equal(list.kind, "matches");
    const first = list.kind === "matches" ? list.matches[0]!.id : "";
    const { state, effects } = after(reading, answer(reading, list));
    assert.deepEqual(state.phase, { name: "reading", cause: "pick", slow: false });
    assert.deepEqual(state.list, { view: list, picked: first });
    assert.equal(state.text, "");
    assert.deepEqual(submits(effects)[0]?.fields, { text: "", operation: "", pick: first, ticket: String(state.ticket) });
    const settled = after(state, answer(state, inspectText(engine, { text: "", operation: "", pick: first }))).state;
    assert.equal(settled.view?.kind, "decision");
    assert.equal(settled.list?.picked, first);
  });

  test("to a response with no resolved outcome lists its rows, and picks none", () => {
    const link = "receipt=1&p=fiserv&a=ipg-rest-v2&r=transactionState:CAPTURED&u=1";
    const reading = after(initial(EXAMPLES), { type: "link", link }).state;
    const list = inspectText(engine, { text: "", operation: "", link });
    const { state, effects } = after(reading, answer(reading, list));
    assert.deepEqual(state.phase, { name: "settled", cause: "link" });
    assert.equal(state.view, list);
    assert.deepEqual([state.text, state.status.text], ["", "1 matching field. Choose one."]);
    assert.equal(submits(effects).length, 0);
    const id = list.kind === "matches" ? list.matches[0]!.id : "";
    assert.equal(submits(after(state, { type: "pick", id }).effects)[0]?.fields.pick, id);
  });

  test("that cannot be read leaves the box as it was", () => {
    const reading = after(initial(EXAMPLES), { type: "link", link: "receipt=2" }).state;
    const { state, effects } = after(reading, answer(reading, inspectText(engine, { text: "", operation: "", link: "receipt=2" })));
    assert.equal(state.text, BRAINTREE);
    assert.deepEqual(state.status, { text: "This link needs a newer version of this page.", quiet: false });
    assert.ok(!has(effects, "focus"));
  });
});

describe("R16: a pick", () => {
  test("keeps its list, marked, above the decision it reads", () => {
    const listed = settledOn("2001");
    assert.equal(listed.view?.kind, "matches");
    const id = listed.view?.kind === "matches" ? listed.view.matches[0]!.id : "";
    const picked = after(listed, { type: "pick", id }).state;
    assert.equal(picked.list?.picked, id);
    const { state, effects } = after(picked, answer(picked, inspectText(engine, { text: "", operation: "", pick: id })));
    assert.equal(state.view?.kind, "decision");
    assert.equal(state.list?.picked, id);
    assert.ok(has(effects, "reveal") && !has(effects, "focus"));
  });
});

describe("R17: a part", () => {
  const CRM = JSON.stringify(
    { contact: { name: "Ada Quillfeather" }, lastPayment: { status: "processor_declined", processorResponseCode: "2001" } },
    null,
    2,
  );

  test("reads an object inside an unrecognized response on its own, then shows and focuses the receipt", () => {
    const start = settledOn(CRM);
    const [part] = (start.view as { parts?: Part[] }).parts ?? [];
    assert.deepEqual(part, { path: "$.lastPayment", label: "Read the object at line 5 as Braintree / transaction" });
    const { state, effects } = after(start, { type: "part", path: part.path });
    assert.deepEqual(state.phase, { name: "reading", cause: "part", slow: false });
    assert.deepEqual(state.commit, { ticket: start.ticket + 1, cause: "part" });
    assert.deepEqual(submits(effects)[0]?.fields, { text: CRM, operation: "", part: "$.lastPayment", ticket: String(start.ticket + 1) });
    const shown = after(state, answer(state, inspectText(engine, { text: CRM, operation: "", part: part.path })));
    assert.equal(shown.state.view?.kind, "decision");
    assert.deepEqual(shown.state.status, { text: "Read from the object at line 5. Insufficient funds", quiet: true });
    assert.deepEqual(
      shown.effects.filter((effect) => effect.type === "reveal" || effect.type === "focus"),
      [{ type: "reveal" }, { type: "focus", to: "receipt" }],
    );
  });

  test("waits for the response to be read", () => {
    const typing = after(settledOn(CRM), { type: "input", text: `${CRM} `, cause: "type" }).state;
    assert.equal(after(typing, { type: "part", path: "$.lastPayment" }).effects.length, 0);
  });
});

describe("R18: Close", () => {
  const CUT = STRIPE.slice(0, -2);

  test("reads JSON that stops early again with its brackets closed, then shows and focuses the receipt", () => {
    const start = settledOn(CUT);
    assert.equal(start.view?.kind, "invalid");
    assert.deepEqual(start.status, { text: "This JSON stops early: 2 brackets are still open at the end.", quiet: false });
    const { state, effects } = after(start, { type: "close" });
    assert.deepEqual(state.phase, { name: "reading", cause: "close", slow: false });
    assert.deepEqual(state.commit, { ticket: start.ticket + 1, cause: "close" });
    assert.deepEqual(submits(effects)[0]?.fields, { text: CUT, operation: "", close: "1", ticket: String(start.ticket + 1) });
    const shown = after(state, answer(state, read(CUT, "", true)));
    assert.equal(shown.state.view?.kind, "decision");
    assert.deepEqual(
      shown.effects.filter((effect) => effect.type === "reveal" || effect.type === "focus"),
      [{ type: "reveal" }, { type: "focus", to: "receipt" }],
    );
  });

  test("is offered only for a settled read that stops early with something to read", () => {
    for (const text of ["{", '{"a": "b" "c": 1}', STRIPE]) {
      assert.equal(after(settledOn(text), { type: "close" }).effects.length, 0, text);
    }
    const reading = after(initial(EXAMPLES), { type: "input", text: CUT, cause: "paste" }).state;
    assert.equal(after(reading, { type: "close" }).effects.length, 0);
  });

  test("a Close that failed to load is tried again as a Close", () => {
    const { state } = after(settledOn(CUT), { type: "close" });
    const failed = after(state, answer(state, CATALOG_FAILED)).state;
    const retried = after(failed, { type: "retry" });
    assert.equal(submits(retried.effects)[0]?.fields.close, "1");
  });
});

describe("R19 to R22: results", () => {
  test("R19: a slow read says so", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const { state } = after(pasted, { type: "slow" });
    assert.deepEqual(state.status, { text: READING, quiet: false });
    assert.deepEqual(state.phase, { name: "reading", cause: "paste", slow: true });
  });

  test("R20: a result for an older submission is dropped", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }, { type: "input", text: "2001", cause: "paste" }).state;
    const { state } = after(pasted, { type: "result", ticket: pasted.ticket - 1, view: read(STRIPE) });
    assert.equal(state, pasted);
  });

  test("R21: a failed load says so with Try again, and offline waits for the connection", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const failed = after(pasted, answer(pasted, CATALOG_FAILED));
    assert.deepEqual(failed.state.phase, { name: "failed", why: "catalog" });
    assert.deepEqual(failed.state.status, { text: CATALOG_FAILED.text, quiet: false });
    assert.ok(!has(failed.effects, "listen-online"));
    const offline = after(pasted, answer(pasted, OFFLINE));
    assert.deepEqual(offline.state.phase, { name: "failed", why: "offline" });
    assert.ok(has(offline.effects, "listen-online"));
  });

  test("R22: a decision settles with its outcome as a quiet status", () => {
    const state = settledOn(STRIPE);
    assert.deepEqual(state.phase, { name: "settled", cause: "paste" });
    assert.deepEqual(state.status, { text: "Insufficient funds", quiet: true });
    assert.equal(state.commit, null);
    assert.deepEqual(state.read, { text: STRIPE, operation: "" });
  });
});

describe("R23 and R24: reading again", () => {
  test("R23: reconnecting resends the last submission once, without scrolling", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const offline = after(pasted, answer(pasted, OFFLINE)).state;
    const online = after(offline, { type: "online" });
    assert.deepEqual(online.state.phase, { name: "reading", cause: "online", slow: false });
    assert.deepEqual(submits(online.effects)[0]?.fields, { text: STRIPE, operation: "", ticket: "2" });
    assert.equal(online.state.commit, null);
    // The automatic retry fails too: it does not listen again.
    const again = after(online.state, answer(online.state, OFFLINE));
    assert.ok(!has(again.effects, "listen-online"));
    assert.equal(after(settledOn(STRIPE), { type: "online" }).effects.length, 0);
  });

  test("R24: Try again resends what failed, a link or a pick as itself", () => {
    const shared = after(initial([]), { type: "shared", link: "#inspect=x" }).state;
    const failed = after(shared, answer(shared, CATALOG_FAILED)).state;
    const { state, effects } = after(failed, { type: "retry" });
    assert.deepEqual(submits(effects)[0]?.fields, { text: "", operation: "", shared: "#inspect=x", ticket: "2" });
    assert.deepEqual(state.commit, { ticket: 2, cause: "retry" });
    assert.equal(after(settledOn(STRIPE), { type: "retry" }).effects.length, 0);
  });
});

describe("R25: a batch's events", () => {
  const ATTEMPTS = JSON.stringify(
    [
      { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21" },
      { status: "processor_declined", processorResponseCode: "2000" },
    ],
    null,
    2,
  );

  test("a batch settles on its first event; another shows with its status and the box scrolled to it", () => {
    const start = settledOn(ATTEMPTS);
    assert.equal(start.view?.kind, "batch");
    assert.equal(start.event, 0);
    assert.deepEqual(start.status, { text: "2 events. Event 1: Insufficient funds · Stop recurring 21", quiet: true });
    const { state, effects } = after(start, { type: "event", index: 1 });
    assert.equal(state.event, 1);
    assert.deepEqual(state.status, { text: "Event 2 of 2: Do not honor", quiet: true });
    // Never a reveal: the page stays where it is.
    assert.deepEqual(effects, [{ type: "scroll-box", to: (start.view as BatchView).events[1]!.at }]);
    const again = after(state, { type: "inspect", key: false }).state;
    assert.equal(after(again, answer(again, read(ATTEMPTS))).state.event, 0);
  });

  test("changes nothing outside a batch or past its end", () => {
    assert.equal(after(settledOn(STRIPE), { type: "event", index: 0 }).effects.length, 0);
    assert.equal(after(settledOn(ATTEMPTS), { type: "event", index: 2 }).effects.length, 0);
  });
});

describe("R26 to R28: clearing and leaving", () => {
  test("R26: Clear empties the box and the result, keeps a chosen operation and focuses the box", () => {
    const chosen = after(settledOn(STRIPE), { type: "operation", value: "stripe error" }).state;
    const { state, effects } = after(chosen, { type: "clear" }, answer(chosen, read(STRIPE, "stripe error")));
    assert.deepEqual(state.phase, { name: "empty" });
    assert.equal(state.text, "");
    assert.equal(state.view, null);
    assert.deepEqual(state.status, { text: "", quiet: true });
    assert.deepEqual(state.ui, { operation: "stripe error", chosen: true });
    assert.ok(effects.some((effect) => effect.type === "focus" && effect.to === "box"));
  });

  test("R27: a scroll after the submission cancels the reveal", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }, { type: "user-scroll" }).state;
    assert.equal(pasted.commit, null);
    const { effects } = after(pasted, answer(pasted, read(STRIPE)));
    assert.ok(!has(effects, "reveal"));
  });

  test("R28: leaving the page puts the first example back and forgets the last submission", () => {
    const pasted = after(initial(EXAMPLES), { type: "input", text: STRIPE, cause: "paste" }).state;
    const { state } = after(pasted, { type: "pagehide" });
    assert.deepEqual(state.phase, { name: "example", index: 0 });
    assert.equal(state.text, BRAINTREE);
    assert.equal(state.lastSubmit, null);
    assert.ok(state.ticket > pasted.ticket);
    assert.equal(after(state, answer(pasted, read(STRIPE))).state, state);
    assert.deepEqual(after(initial([]), { type: "pagehide" }).state.phase, { name: "empty" });
  });
});

describe("R29 to R31: what the inspector opens with", () => {
  test("R29: an old link is read with the box left empty", () => {
    const { state, effects } = after(initial([]), { type: "shared", link: "#inspect=x" });
    assert.equal(state.text, "");
    assert.deepEqual(submits(effects)[0]?.fields, { text: "", operation: "", shared: "#inspect=x", ticket: "1" });
    assert.deepEqual(state.commit, { ticket: 1, cause: "shared" });
  });

  test("R30: text typed before the scripts ran is read in detect mode", () => {
    const { state, effects } = after(initial(EXAMPLES), { type: "early", text: STRIPE });
    assert.equal(state.text, STRIPE);
    assert.deepEqual(state.ui, { operation: "", chosen: false });
    assert.deepEqual(submits(effects)[0]?.fields, { text: STRIPE, operation: "", ticket: "1" });
    const blank = after(initial(EXAMPLES), { type: "early", text: "" }).state;
    assert.deepEqual(blank.phase, { name: "empty" });
  });

  test("R31: a response pasted into search is read as the dialog opens", () => {
    const { state } = after(initial([]), { type: "initial", text: STRIPE });
    assert.deepEqual(state.phase, { name: "reading", cause: "initial", slow: false });
    assert.equal(after(settledOn(STRIPE), { type: "initial", text: STRIPE }).effects.length, 0);
  });
});

describe("R32 to R34: events with nothing to do", () => {
  test("R32: an operation chosen for an empty box waits for text", () => {
    const cleared = after(initial(EXAMPLES), { type: "clear" }).state;
    const { state, effects } = after(cleared, { type: "operation", value: "stripe error" });
    assert.deepEqual(state.ui, { operation: "stripe error", chosen: true });
    assert.deepEqual(state.phase, { name: "empty" });
    assert.deepEqual(effects, []);
  });

  test("R33: a late result or slow timer outside a read changes nothing", () => {
    const state = settledOn(STRIPE);
    assert.equal(reduce(state, { type: "slow" }).state, state);
    assert.equal(reduce(state, answer(state, read("2001"))).state, state);
  });

  test("R34: a late pause outside typing changes nothing", () => {
    const state = settledOn(STRIPE);
    assert.equal(reduce(state, { type: "debounced" }).state, state);
  });
});
