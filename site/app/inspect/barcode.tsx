// The barcode on the ticket of the homepage's receipt. Its bars come from the processor and the decision's code, so
// a receipt prints the same bars on every visit, and two receipts seldom print the same. The server and the browser
// draw the same SVG, which has no style attribute. It loads with the homepage, which hands it to the receipt.
import { linesOf } from "./outcome.ts";
import type { DecisionView } from "./types.ts";

/**
 * Bar and gap widths, in turn, from a seed: two thin bars, 28 bars with their gaps, then two more thin bars. The
 * seed's FNV-1a hash starts an xorshift, whose bits are the same whether a step leaves them signed or not.
 */
export function bars(seed: string): number[] {
  let x = 0x811c9dc5;
  for (const character of seed) x = Math.imul(x ^ character.codePointAt(0)!, 0x01000193);
  x ||= 1;
  const widths = [1, 1, 1, 1];
  for (let i = 0; i < 28; i++) {
    x ^= x << 13;
    x ^= x >>> 17;
    x ^= x << 5;
    widths.push(1 + ((x & 3) % 3), 1 + ((x >>> 2) & 1));
  }
  widths.push(1, 1, 1);
  return widths;
}

/** The seed of a decision's bars: its processor and primary code, else its first code in the catalog, else the processor. */
export function seedOf(view: DecisionView) {
  const { lines, primary } = linesOf(view);
  const code = (primary ?? lines.find((line) => line.entry)?.entry)?.code;
  return code ? `${view.call.processor}|${code}` : view.call.processor;
}

/**
 * The bars, as one line as tall as the barcode and dashed: each dash a bar and each gap the space after it. That
 * draws what a rectangle per bar would in a tenth of the markup, which the homepage's first load has no room for.
 * home.css gives the line its stroke and the barcode its size.
 */
export function Barcode({ seed }: { seed: string }) {
  const widths = bars(seed);
  const sum = widths.reduce((total, width) => total + width);
  return (
    <svg className="barcode" viewBox={`0 0 ${sum} 24`} aria-hidden="true">
      <path d={`M0 12h${sum}`} strokeDasharray={widths.join(" ")} />
    </svg>
  );
}
