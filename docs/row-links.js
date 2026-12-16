// Keep the code itself a normal link, including when clipboard access is unavailable.
(() => {
  // Use one event handler for even the largest tables. Without scripts all citations stay visible.
  document.addEventListener("click", event => {
    const toggle = event.target.closest(".sources button");
    if (toggle) toggle.setAttribute("aria-expanded", toggle.getAttribute("aria-expanded") !== "true");
  });
  document.documentElement.classList.add("rows-enabled");

  // Center the current provider without moving the page away from its linked row.
  if (!CSS.supports("scroll-initial-target: nearest")) {
    document.addEventListener("DOMContentLoaded", () => {
      const sidebar = document.getElementById("sections");
      const current = sidebar.querySelector('[aria-current="page"]');
      if (current) sidebar.scrollTop = current.offsetTop + (current.offsetHeight - sidebar.clientHeight) / 2;
    });
  }

  // Filter the already rendered tables. Queries stay in this tab.
  const filter = document.getElementById("filter");
  if (filter) {
    const query = filter.querySelector("input");
    const field = filter.querySelector("select");
    const reset = filter.querySelector("button");
    const status = document.querySelector(".matches");
    const groups = [...document.querySelectorAll(".field-group")];
    const fields = groups.flatMap(group => [...group.querySelectorAll("h3")]);
    let rows;

    function update() {
      const text = query.value.trim().toLowerCase();
      const active = Boolean(text || field?.value);
      rows ??= fields.flatMap(heading => [...heading.nextElementSibling.querySelectorAll("tbody tr")].map(row => ({
        heading, row,
        code: row.querySelector(".key").textContent.toLowerCase(),
        words: (row.querySelector(".meaning").textContent + " " + row.querySelector(".action").textContent).toLowerCase(),
      })));
      const selected = field?.value;
      const exact = text && rows.some(r => (!selected || r.heading.id === selected) && r.code === text);
      const counts = new Map();
      let total = 0;
      for (const { heading, row, code, words } of rows) {
        const matches = exact ? code === text : code.includes(text) || words.includes(text);
        row.hidden = !matches || Boolean(selected && heading.id !== selected);
        if (!row.hidden) {
          counts.set(heading, (counts.get(heading) || 0) + 1);
          total++;
        }
      }
      for (const heading of fields) {
        heading.hidden = heading.nextElementSibling.hidden = !counts.has(heading);
        heading.querySelector("span").textContent = (counts.get(heading) || 0).toLocaleString("en-US");
      }
      for (const group of groups) group.hidden = !group.querySelector("h3:not([hidden])");
      reset.hidden = !active;
      if (!active) status.textContent = "";
      else if (!total) status.textContent = "No matches. Check the code or try another field.";
      else status.textContent = total + (exact ? " exact" : "") + (total === 1 ? " match" : " matches");
    }

    function resetFilters() {
      query.value = "";
      if (field) field.value = "";
      update();
    }

    function clear() {
      resetFilters();
      query.focus();
    }

    query.addEventListener("input", update);
    field?.addEventListener("change", update);
    reset.addEventListener("click", clear);
    filter.addEventListener("keydown", event => {
      if (event.key === "Escape" && !reset.hidden) {
        event.preventDefault();
        clear();
      }
    });
    function revealTarget() {
      const target = document.querySelector(":target");
      if (!target || reset.hidden) return;
      if (target.closest("[hidden]")) {
        resetFilters();
        target.scrollIntoView();
      }
    }
    window.addEventListener("hashchange", revealTarget);
    // Reopening the current fragment from search or comparison fires no hashchange.
    document.addEventListener("reveal-row", revealTarget);
    filter.hidden = false;
  }

  const notice = document.createElement("div");
  notice.className = "row-copy-notice";
  notice.setAttribute("role", "status");
  document.body.append(notice);
  let timer;

  document.addEventListener("click", async (event) => {
    const button = event.target.closest(".row-copy");
    if (!button) return;

    const link = button.parentElement.querySelector(".row-link");
    const url = new URL(link.href);
    let linkForClipboard = url.href;
    if (url.protocol === "file:") {
      const path = url.pathname.split("/").slice(-2).join("/");
      linkForClipboard = new URL(path + url.hash, "https://pwngh.github.io/decline/").href;
    }
    try {
      await navigator.clipboard.writeText(linkForClipboard);
      notice.textContent = "Row link copied.";
    } catch {
      clearTimeout(timer);
      const field = document.createElement("input");
      field.type = "text";
      field.readOnly = true;
      field.value = linkForClipboard;
      field.setAttribute("aria-label", "Row link to copy");
      notice.textContent = "Use your system copy command. ";
      notice.append(field);
      field.focus();
      field.select();
      field.addEventListener("blur", () => notice.replaceChildren(), { once: true });
      return;
    }
    clearTimeout(timer);
    timer = setTimeout(() => { notice.textContent = ""; }, 3000);
  });
})();
