// Brings a new result into view when its outcome is out of view, inside whatever scrolls it: the page, or
// the search dialog's body. A result already in view stays where it is, so nothing jumps.

/** Room kept below the outcome, as a phone's open keyboard leaves the visual viewport shorter. */
const BOTTOM = 16;

/** The nearest ancestor that scrolls, or null for the page itself. */
function scrollerOf(element: HTMLElement) {
  for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
    if (/auto|scroll/u.test(getComputedStyle(parent).overflowY) && parent.scrollHeight > parent.clientHeight) return parent;
  }
  return null;
}

/**
 * The first thing the output shows: the receipt, or a list or message that stands in for one. A quiet
 * status is left out, since the block below states the same outcome.
 */
function blockOf(output: HTMLElement) {
  const receipt = output.querySelector<HTMLElement>(".receipt");
  if (receipt) return receipt;
  for (const child of output.children) {
    if (!(child instanceof HTMLElement) || !child.textContent) continue;
    if (child.classList.contains("inspector-status") && child.classList.contains("is-quiet")) continue;
    return child;
  }
}

/** The line that must show: a receipt's first stop band, else its outcome heading; a block's first line. */
function targetOf(block: HTMLElement) {
  if (!block.classList.contains("receipt")) return block.firstElementChild ?? block;
  return block.querySelector(".stamp .alert") ?? block.querySelector(".outcome :is(h2, h3)") ?? block;
}

export function reveal(output: HTMLElement) {
  const block = blockOf(output);
  if (!block) return;
  const scroller = scrollerOf(block);
  const viewport = visualViewport;
  let top = viewport?.offsetTop ?? 0;
  let bottom = top + (viewport?.height ?? innerHeight) - BOTTOM;
  if (scroller) {
    const box = scroller.getBoundingClientRect();
    top = Math.max(top, box.top);
    bottom = Math.min(bottom, box.bottom);
  }
  const start = block.getBoundingClientRect().top;
  if (start >= top && targetOf(block).getBoundingClientRect().bottom <= bottom) return;
  // The block's scroll margin keeps a little of what is above it in view.
  const margin = parseFloat(getComputedStyle(block).scrollMarginTop) || 0;
  const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
  if (scroller) scroller.scrollTo({ top: scroller.scrollTop + start - top - margin, behavior });
  else scrollTo({ top: scrollY + start - top - margin, behavior });
}
