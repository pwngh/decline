// One language choice for every code sample on the site, kept in this browser so the next page opens
// on it. Only the choice is kept: never anything pasted. Nothing is kept until a visitor picks one.
//
// A set of samples reads the choice with `useLanguage(offered)` and records a pick with
// `chooseLanguage(choice)`. LanguageTabs (components/language-tabs.tsx) does both for radio tabs, and the
// homepage receipt's Code tab does both for its buttons. A set can also show a language without keeping
// it, with `showLanguage(choice)`: the homepage's CLI and MCP. The sets that offer it follow it, and the
// rest stay on the choice kept.
import { useSyncExternalStore } from "react";

/** The languages Decline ships, as every picker labels them. */
export const CHOICES = ["JavaScript", "Python", "PHP", "CLI", "MCP", "HTTP"] as const;
export type Choice = (typeof CHOICES)[number];

const KEY = "decline:language";
const CHANGE = "decline:language";

function stored(): Choice | undefined {
  try {
    const value = localStorage.getItem(KEY);
    return CHOICES.find((choice) => choice === value);
  } catch {
    // Storage can be turned off. The choice then lasts for this page only.
    return undefined;
  }
}

let current: Choice | undefined;
// A language shown on this page and not kept.
let shown: Choice | undefined;

function read() {
  return current ?? stored();
}

const here = () => shown;

/** The language chosen last, here or in another tab, if a visitor has picked one. */
export function chosenLanguage(): Choice | undefined {
  return read();
}

/** Keeps a language for every page, and tells every sample on this page to switch to it. */
export function chooseLanguage(choice: Choice) {
  current = choice;
  shown = undefined;
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    // Storage can be turned off.
  }
  dispatchEvent(new Event(CHANGE));
}

/** Shows a language on this page for the sets that offer it, without keeping it. */
export function showLanguage(choice: Choice) {
  shown = choice;
  dispatchEvent(new Event(CHANGE));
}

/** Calls `change` whenever a language is chosen, here or in another tab. Returns the function that stops it. */
export function watchLanguage(change: () => void) {
  const other = (event: StorageEvent) => {
    if (event.key !== KEY) return;
    // Another tab or window chose. Its choice is in storage, so read it from there.
    current = shown = undefined;
    change();
  };
  addEventListener(CHANGE, change);
  addEventListener("storage", other);
  return () => {
    removeEventListener(CHANGE, change);
    removeEventListener("storage", other);
  };
}

/**
 * The tab a set shows: the chosen language when the set offers it, else the fallback. A choice the set
 * does not offer stays chosen for the sets that do.
 */
export function offeredChoice<T extends Choice>(offered: readonly T[], chosen: Choice | undefined, fallback: T = offered[0]!): T {
  return offered.find((choice) => choice === chosen) ?? fallback;
}

/**
 * The language shown on this page when this set offers it, else the language chosen last when this set
 * offers it, else `fallback`. Pages are pre-rendered with the fallback, so the stored choice applies once
 * the page's scripts run.
 */
export function useLanguage<T extends Choice>(offered: readonly T[], fallback: T = offered[0]!): T {
  const chosen = useSyncExternalStore(watchLanguage, read, () => undefined);
  const local = useSyncExternalStore(watchLanguage, here, () => undefined);
  return offeredChoice(offered, offered.some((choice) => choice === local) ? local : chosen, fallback);
}
