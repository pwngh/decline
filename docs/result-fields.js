(() => {
  const panel = document.getElementById("result-fields");
  if (!panel) return;

  // Keep fixed coordinates relative to the viewport, outside the guide's CSS container.
  document.body.append(panel);
  panel.tabIndex = -1;
  let active;
  let pinned = false;
  let timer;

  function close() {
    clearTimeout(timer);
    if (active && panel.contains(document.activeElement)) active.focus({ preventScroll: true });
    active?.setAttribute("aria-expanded", "false");
    active = null;
    pinned = false;
    panel.hidden = true;
  }

  function place() {
    if (!active) return;
    const box = active.getBoundingClientRect();
    const { clientWidth: width, clientHeight: height } = document.documentElement;
    if (box.bottom <= 0 || box.top >= height) return close();
    const gap = 4;
    const edge = 8;
    const above = Math.max(0, box.top - gap - edge);
    const below = Math.max(0, height - box.bottom - gap - edge);
    const opensBelow = below >= panel.scrollHeight + 2 || below >= above;
    panel.style.maxHeight = `${opensBelow ? below : above}px`;
    panel.style.top = opensBelow ? `${box.bottom + gap}px` : "auto";
    panel.style.bottom = opensBelow ? "auto" : `${height - box.top + gap}px`;
    panel.style.left = `${Math.max(edge, Math.min(box.left, width - panel.offsetWidth - edge))}px`;
  }

  function open(button) {
    clearTimeout(timer);
    if (button === active) return;
    const template = document.getElementById(`fields-${button.dataset.fields}`);
    if (!template) return;
    close();
    active = button;
    active.setAttribute("aria-expanded", "true");
    panel.replaceChildren(template.content.cloneNode(true));
    panel.setAttribute("aria-label", `${button.textContent} result fields`);
    panel.hidden = false;
    panel.scrollTop = 0;
    place();
  }

  function leave() {
    clearTimeout(timer);
    // Allow the pointer to cross the small gap between the token and the preview.
    timer = setTimeout(() => {
      if (!pinned && !active?.matches(":focus-visible, :hover") &&
          !panel.matches(":hover, :focus-within")) close();
    }, 180);
  }

  for (const button of document.querySelectorAll("button[data-fields]")) {
    button.addEventListener("pointerenter", event => {
      if (!pinned && event.pointerType !== "touch" && !event.buttons) open(button);
    });
    button.addEventListener("pointerleave", leave);
    button.addEventListener("focus", () => open(button));
    button.addEventListener("click", event => {
      if (button === active && pinned) return close();
      open(button);
      pinned = true;
      if (event.detail === 0) panel.focus({ preventScroll: true });
    });
  }

  panel.addEventListener("pointerenter", () => clearTimeout(timer));
  panel.addEventListener("pointerleave", leave);
  for (const type of ["pointerdown", "focusin"]) {
    document.addEventListener(type, event => {
      if (active && !active.contains(event.target) && !panel.contains(event.target)) close();
    });
  }
  document.addEventListener("keydown", event => {
    if (!active) return;
    if (event.key === "Escape" || (event.key === "Tab" && document.activeElement === panel)) {
      close();
      if (event.key === "Escape") event.preventDefault();
    }
  });
  window.addEventListener("scroll", place, { passive: true });
  window.addEventListener("resize", place);
})();
