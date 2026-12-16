// Documentation pages keep their navigation visible when scripts are disabled.
(() => {
  const toggle = document.querySelector(".menu-toggle");
  if (!toggle) return;

  const sections = document.getElementById(toggle.getAttribute("aria-controls"));
  const mobile = matchMedia("(max-width: 52rem)");
  const collapse = () => toggle.setAttribute("aria-expanded", "false");
  function syncMenu() {
    const moveFocus = mobile.matches && sections.contains(document.activeElement);
    toggle.hidden = !mobile.matches;
    collapse();
    if (moveFocus) toggle.focus();
  }
  syncMenu();
  mobile.addEventListener("change", syncMenu);
  toggle.addEventListener("click", () => {
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    if (open) {
      const current = sections.querySelector('[aria-current="page"]');
      if (current) sections.scrollTop = current.offsetTop + (current.offsetHeight - sections.clientHeight) / 2;
    }
  });
  sections.addEventListener("click", event => {
    if (event.target.closest("a")) collapse();
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
    if (toggle.getAttribute("aria-expanded") === "true" && !document.querySelector("dialog[open]")) {
      collapse();
      toggle.focus();
    }
  });
})();

// Typing filters the local index. Users can explicitly share recognized catalog terms in a URL.
(() => {
  const trigger = document.querySelector(".search-trigger");
  if (!trigger || typeof HTMLDialogElement === "undefined") return;

  const root = new URL(".", document.currentScript.src);
  const shareRoot = root.protocol === "file:" ? new URL("https://pwngh.github.io/decline/") : root;
  const pageSize = 30;
  const dialog = document.createElement("dialog");
  dialog.className = "search-dialog";
  dialog.setAttribute("aria-labelledby", "search-title");
  dialog.innerHTML = `
    <div class="search-layout">
      <div class="search-heading">
        <h2 id="search-title">Search codes</h2>
        <div class="search-tools">
          <button type="button" data-paste>Paste response</button>
          <button type="button" data-close aria-label="Close search">×</button>
        </div>
      </div>
      <div class="search-input">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <circle cx="8" cy="8" r="6"/><path d="m13 13 5 5"/>
        </svg>
        <input type="search" aria-label="Code or meaning" role="combobox" autocomplete="off"
               autocapitalize="none" spellcheck="false" maxlength="256"
               aria-controls="code-results" aria-autocomplete="list" aria-expanded="false"
               placeholder="Code or meaning">
        <button type="button" data-filters aria-expanded="false" aria-controls="search-help">Filters</button>
      </div>
      <div id="search-help" hidden>
        <p>Combine a code or phrase with <code>processor:</code>, <code>api:</code>, <code>field:</code>,
           <code>reason:</code>, <code>baseAction:</code>, <code>cardStatus:</code>, <code>audience:</code> or <code>errorKind:</code></p>
        <button type="button" data-example-query>processor:stripe cardStatus:retire</button>
      </div>
      <div class="search-meta">
        <span class="search-count" role="status"></span>
        <button type="button" data-share>Copy search link</button>
      </div>
      <div class="search-samples" hidden>
        <button type="button" data-example-query>4</button>
        <button type="button" data-example-query>2001</button>
        <button type="button" data-example-query>R10</button>
        <button type="button" data-example-query>do_not_honor</button>
      </div>
      <p class="search-warning" role="status" hidden></p>
      <div class="search-scroll">
        <ul class="search-guides" aria-label="Matching documentation" hidden></ul>
        <ul id="code-results" role="listbox" aria-label="Matching codes"></ul>
        <button type="button" data-more hidden>Show more results</button>
        <button type="button" data-retry hidden>Retry loading codes</button>
      </div>
      <div class="search-actions">
        <button type="button" data-open>Open row</button>
        <button type="button" data-summary title="Ctrl or Cmd + Enter">Copy summary</button>
        <button type="button" data-add aria-label="Add to comparison">+ Compare</button>
      </div>
      <div class="compare-picks" hidden>
        <div role="group" aria-label="Selected for comparison"></div>
        <button type="button" data-compare></button>
      </div>
      <div class="search-note">
        <span class="search-feedback" role="status"></span>
        <span class="search-tip">Search runs in this tab.</span>
      </div>
    </div>`;
  document.body.append(dialog);

  const layout = dialog.querySelector(".search-layout");
  const pasteButton = dialog.querySelector("[data-paste]");
  const add = dialog.querySelector("[data-add]");
  const tray = dialog.querySelector(".compare-picks");
  const chips = tray.querySelector("[role=group]");
  const compare = tray.querySelector("[data-compare]");
  const picks = [];
  let pasteView;
  let compareView;
  let compareNeedsReload = false;
  let toolRequest = 0;
  let incomingComparison;
  let dataVersion;

  function showSearchLayout() {
    toolRequest++;
    compare.disabled = picks.length < 2;
    compareView?.clear();
    pasteButton.disabled = false;
    pasteView?.clear();
    layout.hidden = false;
    dialog.setAttribute("aria-labelledby", "search-title");
  }

  function closeDialog() {
    clearSearch();
    dialog.close();
    returnFocus?.focus({ preventScroll: true });
  }

  function backToSearch(reason) {
    showSearchLayout();
    showFilters(false);
    feedback.textContent = "";
    if (reason) {
      input.value = "reason:" + reason;
      render();
    }
    input.focus();
  }

  function comparisonUrl(records, base) {
    const url = new URL("index.html", base);
    for (const record of records) url.searchParams.append("compare", record.anchor);
    return url;
  }

  async function openTool(name, { hash, catalog } = {}) {
    if (name === "compare" && compareNeedsReload) {
      location.assign(comparisonUrl(picks, root));
      return;
    }
    const request = ++toolRequest;
    incomingComparison = null;
    pasteButton.disabled = compare.disabled = true;
    feedback.textContent = name === "paste" ? "Loading response inspector…" : "Loading comparison…";
    try {
      if (name === "paste") {
        const { createPasteView } = await import(new URL("paste.mjs", root));
        if (!dialog.open || request !== toolRequest) return;
        pasteView ??= createPasteView(dialog, () => backToSearch(), closeDialog);
        input.value = "";
        render();
        layout.hidden = true;
        dialog.setAttribute("aria-labelledby", "paste-title");
        await pasteView.open(hash);
      } else {
        const { createCompareView } = await import(new URL("compare.mjs", root));
        if (!dialog.open || request !== toolRequest || picks.length < 2) return;
        compareView ??= createCompareView(dialog, {
          back: () => backToSearch(), close: closeDialog, findReason: backToSearch,
          shareLink: records => comparisonUrl(records, shareRoot), root,
        });
        layout.hidden = true;
        dialog.setAttribute("aria-labelledby", "compare-title");
        compareView.open([...picks], dataVersion, catalog);
      }
    } catch {
      if (request !== toolRequest) return;
      backToSearch();
      if (root.protocol === "file:") {
        feedback.textContent = "To open this tool, serve the docs on localhost or use the hosted site.";
      } else if (name === "compare") {
        // A failed module import can stay cached until the document reloads.
        compareNeedsReload = true;
        updatePicks();
        feedback.textContent = "Could not load the comparison. When connected, reload it with the selected codes.";
      } else {
        feedback.textContent = "Could not load the response inspector. Reconnect and reload the page.";
      }
    } finally {
      if (request === toolRequest) {
        pasteButton.disabled = false;
        compare.disabled = picks.length < 2;
      }
    }
  }

  pasteButton.addEventListener("click", () => openTool("paste"));
  compare.addEventListener("click", () => openTool("compare"));
  const input = dialog.querySelector("input");
  const list = dialog.querySelector("[role=listbox]");
  const count = dialog.querySelector(".search-count");
  const guideList = dialog.querySelector(".search-guides");
  const warning = dialog.querySelector(".search-warning");
  const help = dialog.querySelector("#search-help");
  const filters = dialog.querySelector("[data-filters]");
  const samples = dialog.querySelector(".search-samples");
  const actions = layout.querySelector(".search-actions");
  const tip = layout.querySelector(".search-tip");
  const feedback = dialog.querySelector(".search-feedback");
  const more = dialog.querySelector("[data-more]");
  const retry = dialog.querySelector("[data-retry]");
  const openRow = dialog.querySelector("[data-open]");
  const summary = dialog.querySelector("[data-summary]");
  const share = dialog.querySelector("[data-share]");

  let records;
  let guides = [];
  let loading;
  let matches = [];
  let selected = -1;
  let limit = pageSize;
  let shareQuery = "";
  let returnFocus = trigger;
  let copySequence = 0;

  function words(value) {
    return value.toLowerCase().replace(/[_\s-]+/g, " ").trim();
  }

  function scopeValue(record, key) {
    if (key === "baseaction") return record.action;
    if (key === "errorkind") return record.kind;
    if (key === "cardstatus") return record.card;
    return record[key];
  }

  function parseQuery(query) {
    const scopes = [];
    const text = query.replace(/(?:^|\s)(processor|api|field|reason|baseAction|audience|errorKind|cardStatus):(?:"([^"]+)"|(\S+))/gi,
      (_, key, quoted, plain) => {
        scopes.push([key.toLowerCase(), (quoted ?? plain).toLowerCase()]);
        return " ";
      }).trim().replace(/^(["'])(.*)\1$/, "$2");
    return { text, scopes };
  }

  function unpack(index) {
    return Object.entries(index.entriesByScope).flatMap(([scope, rows]) => {
      const [processor, api, field] = scope.split("|");
      const [display, path] = index.scopes[scope];
      return rows.map(([code, reason, meaning, action, audience, kind, card, anchor]) => ({
        code, reason, meaning, action, audience, kind, card, anchor, processor, api, field, display, path,
        codeWords: words(code), reasonWords: words(reason), meaningWords: words(meaning),
      }));
    });
  }

  function score(record, text, needle) {
    if (!text || record.code === text) return 0;
    if (/^[+-]?[0-9]+$/.test(text)) return -1;
    if (record.code.toLowerCase() === text.toLowerCase()) return 1;
    if (record.codeWords === needle || record.reasonWords === needle) return 2;
    if (record.codeWords.startsWith(needle)) return 3;
    if (record.reasonWords.includes(needle) || record.meaningWords.includes(needle)) return 4;
    return -1;
  }

  function search(query) {
    const { text, scopes } = parseQuery(query);
    const needle = words(text);
    const groups = [[], [], [], [], []];
    if (scopes.length || needle) {
      for (const record of records) {
        if (!scopes.every(([key, value]) => scopeValue(record, key).toLowerCase() === value)) continue;
        const rank = score(record, text, needle);
        if (rank < 0) continue;
        groups[rank].push(record);
      }
    }
    matches = groups.flat();
    const exact = text ? groups[0].concat(groups[1]) : [];
    const reasons = new Set(exact.map(r => r.reason));
    const actions = new Set(exact.map(r => r.action));
    let message = "";
    if (reasons.size > 1) message = "Meaning depends on the processor, API and field.";
    else if (actions.size > 1) message = "Same reason, different next steps.";
    warning.textContent = message;
    warning.hidden = !message;

    // Build shareable queries from recognized catalog terms only.
    const sample = matches.find(r => !text || r.codeWords === needle || r.reasonWords === needle);
    shareQuery = "";
    if (sample && !/[\r\n\t]/.test(text)) {
      const terms = scopes.map(([key]) => {
        const value = scopeValue(sample, key);
        return key + ":" + (/\s/.test(value) ? '"' + value + '"' : value);
      });
      // Normalized search terms may still be unknown to exact lookup.
      if (text) terms.push(sample.codeWords === needle ? sample.code : sample.reason);
      shareQuery = terms.join(" ");
    }
  }

  function fragmentUrl(record, base) {
    const url = new URL(record.path, base);
    url.hash = record.anchor;
    return url;
  }

  function part(tag, value, className) {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = value;
    return element;
  }

  function setSelected(index, scroll = false) {
    copySequence++;
    feedback.textContent = "";
    list.children[selected]?.setAttribute("aria-selected", "false");
    selected = index;
    const option = list.children[selected];
    if (option) {
      option.setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", option.id);
      if (scroll) option.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
    openRow.disabled = summary.disabled = !option;
    updateAdd();
  }

  function updateAdd() {
    const row = matches[selected];
    add.disabled = !row || picks.length === 3 || picks.includes(row);
  }

  function updatePicks() {
    chips.replaceChildren();
    for (const row of picks) {
      const label = [row.display, row.api, row.field, row.code].join(" ");
      const peers = picks.filter(other => other !== row && other.display === row.display && other.code === row.code);
      // Use the shortest unambiguous field or API when provider and code repeat.
      const names = [r => r.display, r => r.field.split(".").at(-1), r => r.api, r => r.field];
      const distinct = names.find(name => peers.every(other => name(other) !== name(row)));
      const chip = distinct ? distinct(row) + " " + row.code : label;
      const remove = part("button", chip + " ×", "compare-chip");
      remove.type = "button";
      remove.title = label;
      remove.setAttribute("aria-label", "Remove " + label);
      remove.addEventListener("click", () => {
        picks.splice(picks.indexOf(row), 1);
        updatePicks();
        feedback.textContent = row.display + " " + row.code + " removed from comparison.";
        input.focus();
      });
      chips.append(remove);
    }
    tray.hidden = !picks.length;
    compare.disabled = picks.length < 2;
    compare.textContent = compareNeedsReload ? "Reload comparison" :
      "Compare " + picks.length + (picks.length === 1 ? " code" : " codes");
    updateAdd();
  }

  function clearSearch() {
    showFilters(false);
    incomingComparison = null;
    picks.length = 0;
    updatePicks();
    showSearchLayout();
  }

  function human(value) {
    return value.replaceAll("_", " ").replace(/^./, c => c.toUpperCase())
      .replace(/^(Avs|Cvv|Cavv|Ach) /, s => s.toUpperCase());
  }

  function nextStep(r) {
    const action = {
      ask_new_card: "Ask for a different card",
      ask_new_bank: "Ask for another bank account",
      stop: "Stop the attempt",
      stop_recurring: "Stop affected recurring payments",
      treat_as_dispute: "Treat as a dispute",
      no_action: "No action indicated",
    }[r.action] ?? human(r.action);
    if (r.card === "retire") return action + " · Retire card";
    if (r.card === "reverify" && r.action !== "reverify_card") return action + " · Reverify card";
    return action;
  }

  function appendOptions() {
    const fragment = document.createDocumentFragment();
    for (let i = list.children.length; i < Math.min(limit, matches.length); i++) {
      const r = matches[i];
      const option = document.createElement("li");
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      option.setAttribute("aria-posinset", String(i + 1));
      option.setAttribute("aria-setsize", String(matches.length));
      option.id = "search-result-" + i;
      option.dataset.index = String(i);
      const scope = part("span", r.display, "search-scope");
      scope.append(part("code", r.api + " / " + r.field, "search-field"),
        part("code", r.code, "search-code"));
      const verdict = part("span", human(r.reason), "search-action");
      verdict.title = r.reason + " · Next step: " + r.action;
      verdict.append(part("span", " → " + nextStep(r), "search-step"));
      if (r.card === "retire" || ["stop", "stop_recurring", "pause_customer_transfers"].includes(r.action)) {
        option.classList.add("search-risk");
      }
      option.append(scope, verdict,
        part("span", r.meaning, "search-meaning"));
      fragment.append(option);
    }
    list.append(fragment);
    more.hidden = list.children.length >= matches.length;
    input.setAttribute("aria-expanded", String(matches.length > 0));
  }

  function renderGuides(query) {
    const needle = words(query.replace(/[^a-z0-9_ -]/gi, " "));
    guideList.replaceChildren();
    if (needle.length >= 3 && !query.includes(":")) {
      for (const [title, path, terms] of guides) {
        const haystack = words((title + " " + terms).replace(/[^a-z0-9_ -]/gi, " "));
        if (!(" " + haystack + " ").includes(" " + needle + " ")) continue;
        const item = document.createElement("li");
        const link = part("a", title, "search-guide");
        link.href = new URL(path, root);
        link.addEventListener("click", closeDialog);
        item.append(link);
        guideList.append(item);
      }
    }
    guideList.hidden = !guideList.children.length;
  }

  function render() {
    const query = input.value.trim();
    matches = [];
    shareQuery = "";
    if (records && query) search(query);
    else warning.hidden = true;
    feedback.textContent = "";
    list.replaceChildren();
    list.parentElement.scrollTop = 0;
    limit = pageSize;
    appendOptions();
    renderGuides(query);
    setSelected(matches.length ? 0 : -1);
    share.disabled = !shareQuery;
    share.hidden = !query;
    actions.hidden = !matches.length;
    samples.hidden = !records || !!query;
    tip.textContent = !query
      ? "Use + Compare to select two or three codes."
      : "Search runs in this tab.";
    if (!records) {
      if (retry.hidden) count.textContent = "Loading codes…";
      else if (root.protocol === "file:") {
        count.textContent = "To search, serve the docs on localhost or open the live Decline docs. You can still browse the local tables.";
      } else count.textContent = "The search index could not be loaded.";
    } else if (!query) {
      count.textContent = "Enter a code or meaning to search the catalog.";
    } else {
      count.textContent = matches.length ? matches.length + (matches.length === 1 ? " result" : " results") : "No matching codes.";
    }
  }

  async function loadIndex() {
    if (records || loading) return;
    retry.hidden = true;
    render();
    loading = fetch(new URL("search-index.json", root)).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    });
    try {
      const index = await loading;
      records = unpack(index);
      guides = index.guides ?? [];
      dataVersion = index.dataVersion;
    } catch {
      retry.hidden = false;
    } finally {
      loading = null;
      if (dialog.open) {
        render();
        if (records && incomingComparison) restoreComparison();
      }
    }
  }

  function restoreComparison() {
    const { ids, catalog } = incomingComparison;
    incomingComparison = null;
    const byId = new Map(records.map(row => [row.anchor, row]));
    let missing = false;
    for (const id of ids) {
      const row = byId.get(id);
      if (!row) missing = true;
      else if (picks.length < 3 && !picks.includes(row)) picks.push(row);
    }
    updatePicks();
    if (picks.length >= 2 && picks.length === ids.length) {
      openTool("compare", { catalog });
    } else {
      feedback.textContent = missing
        ? "A linked code is missing from this catalog. Select two or three available codes to compare."
        : "This comparison link needs two or three distinct catalog rows. Search for codes to compare.";
    }
  }

  function openSearch(query = "") {
    if (!dialog.open) {
      returnFocus = document.activeElement === document.body ? trigger : document.activeElement;
      input.value = query;
      dialog.showModal();
      render();
      loadIndex();
    }
    input.focus();
  }

  function navigate() {
    const record = matches[selected];
    if (!record) return;
    dialog.close();
    const url = fragmentUrl(record, root);
    if (url.href === location.href) document.dispatchEvent(new Event("reveal-row"));
    location.assign(url);
  }

  async function copy(text, success) {
    const sequence = ++copySequence;
    try {
      await navigator.clipboard.writeText(text);
      if (sequence === copySequence) feedback.textContent = success;
    } catch {
      if (sequence !== copySequence) return;
      feedback.textContent = "Clipboard unavailable. Select the text to copy it.";
      const output = document.createElement("textarea");
      output.readOnly = true;
      output.value = text;
      output.setAttribute("aria-label", "Text to copy");
      feedback.append(output);
      output.focus();
      output.select();
    }
  }

  function copySummary() {
    const r = matches[selected];
    if (!r) return;
    const terms = [r.display, r.api, r.field + "=" + JSON.stringify(r.code), r.reason,
      "Next step: " + r.action, "Error kind: " + r.kind];
    if (r.card !== "unknown") terms.push("Card status: " + r.card);
    terms.push(fragmentUrl(r, shareRoot).href);
    copy(terms.join(" · "), "Ticket summary copied.");
  }

  function showFilters(open) {
    filters.setAttribute("aria-expanded", String(open));
    help.hidden = !open;
  }

  filters.addEventListener("click", () => showFilters(help.hidden));
  for (const sample of layout.querySelectorAll("[data-example-query]")) {
    sample.addEventListener("click", () => {
      incomingComparison = null;
      input.value = sample.textContent;
      showFilters(false);
      render();
      input.focus();
    });
  }

  trigger.hidden = false;
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-keyshortcuts", "Control+k Meta+k /");
  summary.setAttribute("aria-keyshortcuts", "Control+Enter Meta+Enter");
  trigger.addEventListener("click", () => openSearch());
  const compareCodes = document.getElementById("more");
  if (compareCodes) {
    compareCodes.hidden = false;
    compareCodes.addEventListener("click", () => openSearch());
  }
  dialog.querySelector("[data-close]").addEventListener("click", closeDialog);
  dialog.addEventListener("cancel", event => {
    event.preventDefault();
    closeDialog();
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    clearSearch();
    input.value = "";
    render();
  });
  window.addEventListener("pagehide", () => { if (dialog.open) dialog.close(); clearSearch(); });
  input.addEventListener("input", () => {
    showFilters(false);
    incomingComparison = null;
    render();
  });
  add.addEventListener("click", () => {
    const row = matches[selected];
    if (!row || picks.includes(row) || picks.length === 3) return;
    picks.push(row);
    updatePicks();
    input.focus();
    input.select();
    feedback.textContent = row.display + " " + row.code + " added to comparison.";
  });
  retry.addEventListener("click", loadIndex);
  more.addEventListener("click", () => {
    const next = list.children.length;
    limit += pageSize;
    appendOptions();
    setSelected(next, true);
    input.focus({ preventScroll: true });
  });
  list.addEventListener("click", event => {
    const option = event.target.closest("[role=option]");
    if (option) {
      setSelected(Number(option.dataset.index), true);
      input.focus({ preventScroll: true });
    }
  });
  openRow.addEventListener("click", navigate);
  summary.addEventListener("click", copySummary);
  share.addEventListener("click", () => {
    if (!shareQuery) return;
    const url = new URL(shareRoot);
    url.searchParams.set("q", shareQuery);
    copy(url.href, "Search link copied.");
  });
  dialog.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeDialog();
      return;
    }
    if (layout.hidden) return;
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      copySummary();
      return;
    }
    if (event.target !== input) return;
    if (event.key === "Enter") {
      event.preventDefault();
      navigate();
    } else if (matches.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const next = Math.max(0, Math.min(matches.length - 1, selected + (event.key === "ArrowDown" ? 1 : -1)));
      if (next >= list.children.length) {
        limit += pageSize;
        appendOptions();
      }
      setSelected(next, true);
    }
  });
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || event.repeat || dialog.open) return;
    if (event.target.closest("input, textarea, select, [contenteditable]:not([contenteditable=false])")) return;
    const command = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k";
    if (command || (event.key === "/" && !event.ctrlKey && !event.metaKey)) {
      event.preventDefault();
      openSearch();
    }
  });
  const params = new URLSearchParams(location.search);
  function sharedInspection() {
    if (!location.hash.startsWith("#inspect=")) return false;
    clearSearch();
    openSearch();
    openTool("paste", { hash: location.hash });
    return true;
  }
  window.addEventListener("hashchange", sharedInspection);
  if (sharedInspection()) return;
  if (params.has("compare")) {
    const ids = params.getAll("compare");
    incomingComparison = { ids };
    // Start the catalog alongside the index for plausible links. Only the index
    // can confirm row membership. Keep even a failed load until an explicit retry.
    const anchor = /^code(?::(?:[\w.-]|~[\dA-F]{2})+){4}$/;
    if ([2, 3].includes(ids.length) && new Set(ids).size === ids.length && ids.every(id => anchor.test(id))) {
      incomingComparison.catalog = import(new URL("load-catalog.mjs", root)).then(module => module.loadCatalog());
      incomingComparison.catalog.catch(() => {}); // The user may leave before the index arrives.
    }
    openSearch();
  } else if (params.get("q")) {
    openSearch(params.get("q").slice(0, input.maxLength));
  }
})();
