(() => {
  const panel = document.getElementById("result-fields");
  if (!panel) return;

  const contract = panel.hasAttribute("data-contract-inspector");
  if (contract) {
    panel.setAttribute("aria-live", "polite");
    panel.setAttribute("aria-keyshortcuts", "ArrowUp ArrowDown Escape");
    document.querySelector(".reference-inspection-help").hidden = false;
    for (const code of document.querySelectorAll("[data-field-preview]")) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "result-var";
      button.dataset.fields = code.dataset.fieldPreview;
      button.setAttribute("aria-expanded", "false");
      button.setAttribute("aria-controls", panel.id);
      button.textContent = code.textContent;
      code.replaceChildren(button);
    }
  }
  const buttons = [...document.querySelectorAll("button[data-fields]")];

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
    active?.setAttribute("aria-expanded", "false");
    pinned = false;
    active = button;
    active.setAttribute("aria-expanded", "true");
    panel.replaceChildren(template.content.cloneNode(true));
    panel.setAttribute("aria-label", panel.querySelector("h3").textContent);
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

  for (const button of buttons) {
    if (!contract) {
      button.addEventListener("pointerenter", event => {
        if (!pinned && event.pointerType !== "touch" && !event.buttons) open(button);
      });
      button.addEventListener("pointerleave", leave);
      button.addEventListener("focus", () => open(button));
    }
    button.addEventListener("click", event => {
      if (button === active && pinned) return close();
      open(button);
      pinned = true;
      if (contract || event.detail === 0) panel.focus({ preventScroll: true });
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
    if (!active || event.defaultPrevented) return;
    if (contract && (event.key === "ArrowDown" || event.key === "ArrowUp") &&
        (event.target === active || panel.contains(event.target))) {
      event.preventDefault();
      const visible = buttons.filter(button => !button.closest("details:not([open])"));
      const direction = event.key === "ArrowDown" ? 1 : -1;
      const next = visible[visible.indexOf(active) + direction];
      if (next) {
        next.scrollIntoView({ block: "nearest" });
        open(next);
        pinned = true;
      }
      return;
    }
    if (event.key === "Escape" || (event.key === "Tab" && document.activeElement === panel)) {
      close();
      if (event.key === "Escape") event.preventDefault();
    }
  });
  window.addEventListener("scroll", place, { passive: true });
  window.addEventListener("resize", place);
})();
