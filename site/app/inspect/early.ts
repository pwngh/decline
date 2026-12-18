// Text typed or pasted into the homepage's box before the page's scripts ran. Hydration writes the
// example the page was built with back into the box, so entry.client.tsx keeps the text first.
let early: string | undefined;

export function keepEarlyInput() {
  const box = document.querySelector<HTMLTextAreaElement>(".inspector textarea");
  if (box && box.value !== box.defaultValue) early = box.value;
}

/** The kept text, once. */
export function takeEarlyInput() {
  const text = early;
  early = undefined;
  return text;
}
