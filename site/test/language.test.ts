// Checks the language choice kept across pages. Run with `node --test test/*.test.ts`.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToString } from "react-dom/server";

// A page's storage and events, as the browser gives them.
const store = new Map<string, string>();
const events = new EventTarget();
Object.assign(globalThis, {
  localStorage: {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
  },
  addEventListener: events.addEventListener.bind(events),
  removeEventListener: events.removeEventListener.bind(events),
  dispatchEvent: events.dispatchEvent.bind(events),
});

const { CHOICES, chooseLanguage, chosenLanguage, offeredChoice, useLanguage, watchLanguage } = await import("../app/language.ts");

function Sample({ offered }: { offered: ("JavaScript" | "Python" | "PHP" | "CLI")[] }) {
  return createElement("p", null, useLanguage(offered));
}

/** Another tab's pick, as the storage event brings it. */
function pickedElsewhere(key: string, value: string) {
  store.set(key, value);
  dispatchEvent(Object.assign(new Event("storage"), { key }));
}

test("nothing is kept until someone chooses", async () => {
  await import("../app/language.ts");
  assert.equal(store.size, 0);
  assert.equal(chosenLanguage(), undefined);
});

test("pre-rendered pages show the first language offered", () => {
  store.set("decline:language", "PHP");
  assert.equal(renderToString(createElement(Sample, { offered: ["JavaScript", "Python", "PHP"] })), "<p>JavaScript</p>");
  store.clear();
});

test("the choices are the languages Decline ships", () => {
  assert.deepEqual(CHOICES, ["JavaScript", "Python", "PHP", "CLI", "MCP", "HTTP"]);
});

test("a choice is kept under one key and announced to every sample on the page", () => {
  store.clear();
  let heard = 0;
  const stop = watchLanguage(() => heard++);
  chooseLanguage("Python");
  stop();
  chooseLanguage("Python");
  assert.deepEqual([...store], [["decline:language", "Python"]]);
  assert.equal(heard, 1);
  assert.equal(chosenLanguage(), "Python");
});

test("a set that lacks the choice shows its first language and leaves the choice alone", () => {
  store.clear();
  chooseLanguage("CLI");
  assert.equal(offeredChoice(["JavaScript", "Python", "PHP"], chosenLanguage()), "JavaScript");
  assert.equal(offeredChoice(["Python", "PHP"], chosenLanguage(), "PHP"), "PHP");
  assert.equal(offeredChoice(["JavaScript", "CLI"], chosenLanguage()), "CLI");
  assert.deepEqual([...store], [["decline:language", "CLI"]]);
});

test("another tab's choice replaces this page's, and other keys change nothing", () => {
  store.clear();
  let heard = 0;
  const stop = watchLanguage(() => heard++);
  chooseLanguage("PHP");
  pickedElsewhere("decline:language", "HTTP");
  assert.equal(chosenLanguage(), "HTTP");
  pickedElsewhere("decline:other", "Python");
  assert.equal(chosenLanguage(), "HTTP");
  // A stored value that names no language reads as no choice.
  pickedElsewhere("decline:language", "Ruby");
  assert.equal(chosenLanguage(), undefined);
  stop();
  assert.equal(heard, 3);
});
