// A receipt's link, written and read back (8.1 and 8.2 of the homepage spec), over the repository's catalog and
// its corpus of provider responses.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { rowId } from "../content/catalog.ts";
import { createEngine } from "./engine.ts";
import { formatLink, linkNotice } from "./link.ts";
import { headline } from "./outcome.ts";
import { same } from "./reproduce.ts";
import { inspectText } from "./run.ts";
import { readLink } from "./share.ts";
import type { BatchView, DecisionView, InspectorView, MatchesView, MessageView, ShareSpec } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const bindings = json("clients/operations.json");
const engine = createEngine(json("data/catalog.json"), bindings);
const VERSION = engine.catalog.dataVersion;
const ORIGIN = "https://example.test";
const BASE = "/decline/";

function decision(found: InspectorView) {
  assert.equal(found.kind, "decision", JSON.stringify(found).slice(0, 300));
  return found as DecisionView;
}

const read = (response: unknown, operation: string) => decision(inspectText(engine, { text: JSON.stringify(response, null, 2), operation }));
const link = (share: ShareSpec | undefined, tab = "Summary") => formatLink(share!, { tab, base: BASE }, ORIGIN);
/** A link's fragment, as the page reads it from the address: without its `#`. */
const fragment = (href: string) => href.slice(href.indexOf("#") + 1);
const open = (href: string) => inspectText(engine, { text: "", operation: "", link: fragment(href) });
const message = (view: InspectorView) => (view as MessageView).text;

const BAD = "This link could not be read. It may be cut off or belong to another catalog.";
const NEWER = "This link needs a newer version of this page.";
const EXAMPLE = `${ORIGIN}${BASE}#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&f=merchantAdviceCode:21&t=summary&c=${VERSION}`;
/** A Braintree subscription webhook, whose subject holds the transaction that failed. */
const WEBHOOK = readFileSync(new URL("site/test/fixtures/braintree-webhook.json", root), "utf8");
/** The webhook's link: the transaction's seven codes, the primary first, then the stop, then the rest. */
const WEBHOOK_LINK =
  `${ORIGIN}${BASE}#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&f=merchantAdviceCode:21` +
  `&f=status:processor_declined&f=processorResponseType:soft_declined&f=avsPostalCodeResponseCode:M` +
  `&f=avsStreetAddressResponseCode:M&f=cvvResponseCode:M&t=summary&c=${VERSION}`;

test("the first example's link names its operation and its two codes", () => {
  const view = read({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction");
  assert.equal(link(view.share), EXAMPLE);
  assert.equal(link(view.share, "JSON"), EXAMPLE.replace("t=summary", "t=json"));
  assert.equal(linkNotice(view.share!), "Link copied. It holds field names and catalog codes only.");
});

test("a field picked for a typed code links to its catalog row", () => {
  const view = decision(inspectText(engine, { text: "", operation: "", pick: rowId("braintree", "node", "merchantAdviceCode", "21") }));
  assert.equal(link(view.share), `${ORIGIN}${BASE}#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=summary&c=${VERSION}`);
});

test("the primary goes first, then stops, then the rest", () => {
  const view = read({ status: "processor_declined", merchantAdviceCode: "21", processorResponseCode: "2001" }, "braintree transaction");
  assert.deepEqual(
    view.share?.items.map(({ field }) => field),
    ["processorResponseCode", "merchantAdviceCode", "status"],
  );
});

test("values without a catalog code stay out, and the link then lists rows", () => {
  const view = read(
    { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21", cvvResponseCode: "Ada Quillfeather" },
    "braintree transaction",
  );
  assert.equal(view.share?.mode, "rows");
  assert.equal(view.share?.omitted, 1);
  assert.doesNotMatch(link(view.share), /Ada|Quillfeather|cvvResponseCode/);
  assert.equal(
    linkNotice(view.share!),
    "Link copied. It holds field names and catalog codes only. 1 field without a catalog entry is left out.",
  );
  assert.match(linkNotice({ ...view.share!, omitted: 2 }), / 2 fields without a catalog entry are left out\.$/);
});

test("a response that decides only beside an operation's literal links to its rows", () => {
  const body = { approved: false, status: "Declined", response_code: "20051", processing: { recommendation_code: "03" } };
  const view = read(body, "checkout.com payment");
  assert.equal(view.reproduction?.literals, true);
  assert.equal(view.share?.mode, "rows");
  assert.doesNotMatch(link(view.share), /approved|false/);
});

test("nothing pasted outside the vocabulary reaches a link", () => {
  const view = read(
    { processorResponseCode: "2001", merchantAdviceCode: "21", subscribers: { "ada.quillfeather@example.com": { plan: "quillfeather" } } },
    "braintree transaction",
  );
  assert.equal(link(view.share), EXAMPLE);
});

test("a decision with no catalog code has no link", () => {
  const view = read({ processorResponseCode: "zq7v" }, "braintree transaction");
  assert.equal(view.share, undefined);
});

test("a link opens on its tab, with its codes in the box and the receipt it was made from", () => {
  const view = read({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction");
  const opened = decision(open(link(view.share, "Code")));
  assert.equal(opened.found, "link");
  assert.equal(opened.tab, "Code");
  assert.deepEqual(opened.loaded, {
    text: JSON.stringify({ processorResponseCode: "2001", merchantAdviceCode: "21" }, null, 2),
    operation: "braintree transaction",
    scope: "Shared link",
    status: "Shared link. ",
  });
  assert.ok(same(opened.result, view.result));
  assert.equal(opened.madeWith, undefined);
  assert.equal(link(opened.share, "Code"), link(view.share, "Code"));
});

test("the webhook links the transaction its subject holds by its codes alone, and the link opens that receipt", () => {
  const view = decision(inspectText(engine, { text: WEBHOOK, operation: "" }));
  assert.equal(view.found, "nested");
  assert.equal(link(view.share), WEBHOOK_LINK);
  const opened = decision(open(WEBHOOK_LINK));
  assert.ok(same(opened.result, view.result));
  // Nothing in the link says where the transaction sat, so the receipt it opens cannot either.
  assert.equal(opened.via, undefined);
  assert.equal(opened.loaded?.scope, "Shared link");
});

test("a part and each event link their own codes, and never where they were read from", () => {
  const attempts = [
    { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21" },
    { status: "processor_declined", processorResponseCode: "2046" },
  ];
  const codes = (code: string, stop = "") =>
    `${ORIGIN}${BASE}#receipt=1&p=braintree&o=transaction&f=processorResponseCode:${code}${stop}&f=status:processor_declined&t=summary&c=${VERSION}`;
  const links = [codes("2001", "&f=merchantAdviceCode:21"), codes("2046")];
  const text = JSON.stringify({ customer: { email: "ada.quillfeather@example.com" }, attempts }, null, 2);
  const part = decision(inspectText(engine, { text, operation: "", part: "$.attempts[1]" }));
  assert.equal(part.found, "part");
  assert.equal(link(part.share), links[1]);
  // The list inside the record, the list on its own and its lines.
  const lines = attempts.map((attempt) => JSON.stringify(attempt)).join("\n");
  const lists = [{ text, part: "$.attempts" }, { text: JSON.stringify(attempts) }, { text: lines }];
  for (const list of lists) {
    const batch = inspectText(engine, { operation: "", ...list }) as BatchView;
    assert.equal(batch.kind, "batch", list.text);
    assert.deepEqual(batch.events.map(({ view }) => link((view as DecisionView).share)), links);
  }
});

test("a link made with another catalog says so", () => {
  const opened = decision(open(EXAMPLE.replace(`c=${VERSION}`, "c=0.73.0")));
  assert.equal(opened.madeWith, "Made with catalog 0.73.0; read here with this page's catalog.");
});

test("a link to one row gives its decision, and one to several rows a list", () => {
  const one = decision(open(`#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=json`));
  assert.deepEqual(one.call, { processor: "braintree", api: "node", field: "merchantAdviceCode", code: "21" });
  assert.deepEqual([one.found, one.tab, one.loaded], ["link", "JSON", { text: "21", operation: "", scope: "Shared link", status: "Shared link. " }]);
  const several = open(`#receipt=1&p=braintree&a=node&r=processorResponseCode:2001&r=merchantAdviceCode:21&r=merchantAdviceCode:21`);
  assert.equal(several.kind, "matches");
  assert.deepEqual(
    (several as MatchesView).matches.map(({ field, code }) => `${field} ${code}`),
    ["processorResponseCode 2001", "merchantAdviceCode 21"],
  );
});

test("a link to a response with no resolved outcome never opens as one", () => {
  const view = decision(inspectText(engine, { text: '{"transactionResult":"UNKNOWN","transactionState":"CAPTURED"}', operation: "" }));
  assert.equal(headline(view), "Outcome unresolved");
  const href = link(view.share);
  assert.equal(href, `${ORIGIN}${BASE}#receipt=1&p=fiserv&a=ipg-rest-v2&r=transactionState:CAPTURED&u=1&t=summary&c=${VERSION}`);
  const opened = open(href) as MatchesView;
  assert.deepEqual([opened.kind, opened.unresolved, opened.matches.length], ["matches", true, 1]);
});

test("a field past a link's last item links to its row", () => {
  const errors = (count: number) => ({ errors: [...Array.from({ length: count }, () => ({})), { code: "CARD_DECLINED" }] });
  assert.equal(read(errors(999), "square error").share?.mode, "response");
  const view = read(errors(1000), "square error");
  assert.deepEqual(view.share?.items, [{ field: "errors[].code", code: "CARD_DECLINED" }]);
  assert.equal(headline(decision(open(link(view.share)))), headline(view));
});

test("a code under parents its field does not have is offered, never read as the outcome", () => {
  for (const [text, operation] of [
    ['ERROR capture failed: {"request":{"transactionState":"CAPTURED"}}', ""],
    ['{"request":{"transactionState":"CAPTURED"}}', "fiserv payment"],
  ] as const) {
    const view = inspectText(engine, { text, operation }) as MatchesView;
    assert.deepEqual([view.kind, view.elsewhere, view.matches.length], ["matches", true, 1], text);
  }
  // Another provider's field of that name is no reason to doubt the chosen one's.
  const chosen = inspectText(engine, { text: '{"additionalData":{"merchantAdviceCode":"21"}}', operation: "jpmorgan payment" });
  assert.equal(chosen.kind, "decision");
  // Part of a response, without its parents, and a key written with them are where the provider sends them.
  for (const text of ['{"decline_code":"do_not_honor"}', '{"error.decline_code":"lost_card"}']) {
    assert.notEqual((inspectText(engine, { text, operation: "" }) as MatchesView).elsewhere, true, text);
  }
});

test("a link outside the grammar is not read, and says why", () => {
  const f = "f=processorResponseCode:2001";
  for (const bad of [
    `receipt=1&p=braintree&o=transaction&f=cardholderName:Ada`,
    `receipt=1&p=braintree&o=transaction&f=processorResponseCode:9999`,
    `receipt=1&p=braintree&o=transaction&${f}&x=${"a".repeat(2048)}`,
    `receipt=1&o=transaction&${f}`,
    `receipt=1&p=braintree&p=stripe&o=transaction&${f}`,
    `receipt=1&p=braintree&o=transaction`,
    `receipt=1&p=braintree&o=transaction&a=node&${f}`,
    `receipt=1&p=braintree&o=transaction&${f}&r=merchantAdviceCode:21`,
    `receipt=1&p=braintree&o=nothing&${f}`,
    `receipt=1&p=nobody&o=transaction&${f}`,
    `receipt=1&p=braintree&o=transaction&${f}&t=raw`,
    `receipt=1&p=braintree&o=transaction&${f}&c=0.74.0!`,
    `receipt=1&p=braintree&o=transaction&${f}:1234`,
    `receipt=1&p=braintree&o=transaction&${f}:1:2`,
    `receipt=1&p=braintree&o=transaction&f=processorResponseCode:%E0%A4%A`,
    `receipt=1&p=braintree&o=transaction${`&${f}`.repeat(33)}`,
    `inspect=1&p=braintree&o=transaction&${f}`,
  ]) {
    assert.equal(message(open(`#${bad}`)), BAD, bad);
  }
  assert.equal(message(open(`#receipt=2&p=braintree&o=transaction&${f}`)), NEWER);
});

test("unknown params are left alone, and the first tab and version win", () => {
  const opened = decision(open(`#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&z=1&t=json&t=code&c=0.1&c=0.2`));
  assert.equal(opened.tab, "JSON");
  assert.equal(opened.madeWith, "Made with catalog 0.1; read here with this page's catalog.");
});

// Every receipt the corpus gives, linked from each tab and read back: the same fields and codes, and for a link that
// names its operation, the same decision. 95 of its 103 decisions have a link (8 read no catalog code), and 66 of
// those name their operation. The rest list rows: a value without a catalog code, or a literal the operation needs.
test("the corpus links round trip", () => {
  const cases: { provider: string; method: string; body: unknown }[] = json("test/provider-responses.json");
  let links = 0;
  let decided = 0;
  for (const { provider, method, body } of cases) {
    const binding = bindings[`${provider}.${method}`];
    const text = typeof body === "string" ? body : JSON.stringify(body, null, 2);
    const view = inspectText(engine, { text, operation: `${binding.processor} ${method}` });
    if (view.kind !== "decision" || !view.share) continue;
    links++;
    for (const tab of ["Summary", "JSON", "Code"]) {
      const href = link(view.share, tab);
      assert.ok(href.length - href.indexOf("#") <= 2048, href);
      const back = readLink(engine, fragment(href));
      assert.ok("share" in back, `${provider} ${method}: ${href}`);
      assert.deepEqual({ ...back.share, omitted: view.share.omitted }, view.share, href);
      assert.equal(back.tab, tab);
    }
    const opened = open(link(view.share));
    if (view.share.mode === "response") {
      assert.ok(opened.kind === "decision" && same(opened.result, view.result), `${provider} ${method}`);
      decided++;
    }
  }
  assert.ok(links >= 94, `${links} links`);
  assert.ok(decided >= 66, `${decided} name their operation`);
});

test("every row a bare code matches links to itself", () => {
  for (const code of ["2001", "21", "R10", "do_not_honor", "05"]) {
    const matches = inspectText(engine, { text: code, operation: "" });
    const rows = matches.kind === "matches" ? matches.matches : [];
    for (const row of rows) {
      const view = decision(inspectText(engine, { text: "", operation: "", pick: row.id }));
      const opened = decision(open(link(view.share)));
      assert.deepEqual(opened.call, view.call);
      assert.ok(same(opened.result, view.result), row.id);
    }
  }
});
