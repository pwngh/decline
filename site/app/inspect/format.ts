// Format and Minify: the box's JSON with new whitespace between its tokens. Strings, numbers and every
// other token stay exactly as written, so neither changes a value, as parsing and printing it again could:
// 1.50 stays 1.50, a long number keeps its digits and an escape stays an escape. They load with the line
// numbers (inspect/marks.tsx), as only the person's own text uses them.
import { MAX_INPUT } from "./limits.ts";

/**
 * The JSON text with `indent` for each level and a line for each member, or with no whitespace between
 * tokens for "". The text must be JSON.
 */
export function reindent(json: string, indent: string) {
  const line = (depth: number) => (indent ? `\n${indent.repeat(depth)}` : "");
  let depth = 0;
  // A string, whitespace, an empty object or array, which stays on one line, or a punctuator.
  return json.replace(/"(?:\\.|[^"\\])*"|\s+|[{[]\s*[}\]]|[{}[\],:]/g, (token) => {
    if (token[0] === '"') return token;
    if (!token.trim()) return "";
    if (token.length > 1) return token[0]! + token.at(-1)!;
    if (token === "{" || token === "[") return token + line(++depth);
    if (token === "}" || token === "]") return line(--depth) + token;
    return token === "," ? token + line(depth) : indent ? ": " : ":";
  });
}

/**
 * Text that is a JSON object or array with something in it, with two spaces a level, as
 * `JSON.stringify(value, null, 2)` writes it. Nothing for anything else, which Format leaves alone.
 */
export function pretty(text: string) {
  const json = text.trim();
  if (text.length > MAX_INPUT || !/^[[{]/.test(json)) return undefined;
  try {
    JSON.parse(json);
  } catch {
    return undefined;
  }
  const formatted = reindent(json, "  ");
  return formatted.includes("\n") ? formatted : undefined;
}

/**
 * Replaces all of the box's text as an edit of the box's own, so ⌘/Ctrl+Z brings the old text back, and
 * says whether it could. Where the browser cannot make that edit, the text is set anyway, with no input
 * event, so the caller passes it on. The box has focus only for the edit.
 */
export function replaceText(box: HTMLTextAreaElement, text: string) {
  const before = document.activeElement;
  box.focus({ preventScroll: true });
  box.select();
  let undoable = false;
  try {
    undoable = document.execCommand("insertText", false, text) && box.value === text;
  } catch {
    // A browser without this edit.
  }
  if (box.value !== text) box.setRangeText(text, 0, box.value.length);
  box.setSelectionRange(0, 0);
  box.scrollTop = 0;
  if (before instanceof HTMLElement && before !== box && before !== document.body) before.focus({ preventScroll: true });
  else if (before !== box) box.blur();
  return undoable;
}
