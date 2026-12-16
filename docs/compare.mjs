import { loadCatalog } from "./load-catalog.mjs";
import { actions } from "./debugger-data.mjs";

const fields = [
  ["Next step", "action"],
  ["Card status", "card"],
  ["Meaning", "meaning"],
  ["Reason", "reason"],
  ["Field", "field"],
  ["API", "api"],
  ["Processor", "processor"],
  ["Error kind", "kind"],
  ["Audience", "audience"],
];

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function rowHeading(row, label) {
  const header = element("th", label);
  header.scope = "row";
  row.append(header);
}

function codeLink(record, root, close) {
  const link = document.createElement("a");
  const url = new URL(record.path, root);
  url.hash = record.anchor;
  link.href = url;
  link.setAttribute(
    "aria-label",
    [record.display, record.api, record.field, record.code].join(" "),
  );
  link.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (url.href === location.href) document.dispatchEvent(new Event("reveal-row"));
    close();
  });
  link.append(element("code", record.code));
  return link;
}

function nextStep({ action, card }) {
  const step = element("p", actions[action]);
  step.className = "compare-step";
  if (card === "retire") step.append(" Retire the card.");
  if (card === "reverify" && action !== "reverify_card") step.append(" " + actions.reverify_card);
  if (
    card === "retire" ||
    ["stop", "stop_recurring", "pause_customer_transfers"].includes(action)
  ) {
    step.classList.add("compare-warning");
  }
  return step;
}

function overview(records, root, close) {
  const panel = document.createElement("div");
  panel.className = "compare-overview";
  // A matching base action alone can hide a different saved-card instruction.
  const [first] = records;
  const shared = records.every((r) => r.action === first.action && r.card === first.card);
  if (shared) {
    const step = nextStep(first);
    step.prepend(element("b", "Same next step"));
    panel.append(step);
  }
  for (const record of records) {
    const article = document.createElement("article");
    const heading = element("h3", record.display);
    heading.append(codeLink(record, root, close));
    const reason = record.reason
      .replaceAll("_", " ")
      .replace(/^./, (c) => c.toUpperCase())
      .replace(/^(Avs|Cvv|Cavv|Ach) /, (word) => word.toUpperCase());
    article.append(
      heading,
      element("code", record.api + " / " + record.field),
      element("strong", reason),
      element("div", record.meaning),
    );
    if (!shared) article.append(nextStep(record));
    panel.append(article);
  }
  return panel;
}

function comparisonTable(records, root, findReason, close) {
  const table = document.createElement("table");
  table.setAttribute("aria-label", "Code comparison");
  const header = table.createTHead().insertRow();
  header.append(element("th", "Code"));
  const labels = records.map((record) => {
    const duplicate = records.some(
      (r) => r !== record && r.processor === record.processor && r.code === record.code,
    );
    return duplicate ? [record.display, record.api, record.field].join(" · ") : record.display;
  });
  for (const [i, record] of records.entries()) {
    const cell = element("th", labels[i]);
    cell.scope = "col";
    cell.append(codeLink(record, root, close));
    header.append(cell);
  }

  const body = table.createTBody();
  const reasons = new Set();
  for (const [label, key] of fields) {
    const row = body.insertRow();
    rowHeading(row, label);
    for (const record of records) {
      const cell = row.insertCell();
      if (key === "reason" && !reasons.has(record.reason)) {
        const button = element("button", record.reason);
        button.type = "button";
        button.className = "compare-reason";
        button.setAttribute("aria-label", "Same reason: " + record.reason);
        button.title = "Find codes with this reason";
        button.addEventListener("click", () => findReason(record.reason));
        cell.append(button);
        reasons.add(record.reason);
      } else if (key === "meaning") {
        cell.textContent = record.meaning;
      } else {
        cell.append(element("code", record[key]));
      }
    }
  }
  const sources = body.insertRow();
  rowHeading(sources, "Sources");
  const cells = records.map(() => sources.insertCell());
  // On narrow screens a field spans several lines. Label every value with its own code.
  for (const row of body.rows) {
    records.forEach((record, i) => {
      row.cells[i + 1].dataset.record = labels[i] + " · " + record.code;
    });
  }
  return { table, cells };
}

function citations(sources) {
  const list = document.createElement("ul");
  for (const source of sources) {
    const item = document.createElement("li");
    const url = new URL(source.url);
    const link = element("a", url.hostname);
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-describedby", "external");
    const date = element("time", source.checkedAt);
    date.dateTime = source.checkedAt;
    item.append(element("blockquote", source.quote), link, " · ", date);
    list.append(item);
  }
  return list;
}

export function createCompareView(dialog, { back, close, findReason, shareLink, root }) {
  const pane = document.createElement("div");
  pane.className = "compare-layout";
  pane.hidden = true;
  pane.innerHTML = `
    <div class="search-heading">
      <h2 id="compare-title" tabindex="-1">Compare codes</h2>
      <div class="search-tools">
        <button type="button" data-back aria-label="Back to search">Back<span> to search</span></button>
        <button type="button" data-close aria-label="Close">×</button>
      </div>
    </div>
    <div class="compare-modes" role="group" aria-label="Comparison view">
      <button type="button" data-overview>Overview</button>
      <button type="button" data-fields>Fields &amp; sources</button>
    </div>
    <div class="compare-scroll" role="region" aria-label="Compared codes" tabindex="0"></div>
    <div class="search-actions">
      <button type="button" data-share>Copy comparison link</button>
      <button type="button" data-retry hidden>Retry loading sources</button>
      <span class="compare-status" role="status"></span>
    </div>
    <span class="search-feedback" role="status"></span>`;
  dialog.append(pane);
  const container = pane.querySelector(".compare-scroll");
  const status = pane.querySelector(".compare-status");
  const feedback = pane.querySelector(".search-feedback");
  const retry = pane.querySelector("[data-retry]");
  const summary = pane.querySelector("[data-overview]");
  const fieldsButton = pane.querySelector("[data-fields]");
  let selection;

  function showFields(on) {
    summary.setAttribute("aria-pressed", String(!on));
    fieldsButton.setAttribute("aria-pressed", String(on));
    selection.overview.hidden = on;
    selection.table.hidden = !on;
    container.scrollTo(0, 0);
  }
  summary.addEventListener("click", () => showFields(false));
  fieldsButton.addEventListener("click", () => showFields(true));

  async function loadSources(catalogRequest = loadCatalog()) {
    const current = selection;
    status.textContent = "Loading sources…";
    retry.hidden = true;
    try {
      const { catalog, lookup } = await catalogRequest;
      if (selection !== current) return;
      if (catalog.dataVersion !== current.version) {
        status.textContent =
          "The catalog version changed. Reload this page to see matching sources.";
        return;
      }
      current.records.forEach(({ processor, api, field, code }, i) => {
        const result = lookup({ processor, api, field, code });
        const cell = current.cells[i];
        if (result.sources?.length) cell.replaceChildren(citations(result.sources));
        else cell.textContent = "Sources unavailable for this code.";
      });
      status.textContent = "";
    } catch {
      if (selection !== current) return;
      status.textContent = "Could not load sources.";
      retry.hidden = false;
    }
  }

  container.addEventListener("focusin", ({ target }) => {
    if (target.closest("td, th")) target.scrollIntoView({ block: "nearest", inline: "nearest" });
  });
  pane.querySelector("[data-back]").addEventListener("click", back);
  pane.querySelector("[data-close]").addEventListener("click", close);
  retry.addEventListener("click", () => loadSources());
  pane.querySelector("[data-share]").addEventListener("click", async () => {
    const current = selection;
    const url = shareLink(current.records);
    try {
      await navigator.clipboard.writeText(url.href);
      if (selection === current) feedback.textContent = "Comparison link copied.";
    } catch {
      if (selection !== current) return;
      const output = document.createElement("textarea");
      output.readOnly = true;
      output.setAttribute("aria-label", "Comparison link to copy");
      output.value = url.href;
      feedback.replaceChildren("Use your system copy command.", output);
      output.focus();
      output.select();
    }
  });

  return {
    open(records, version, catalogRequest) {
      const { table, cells } = comparisonTable(records, root, findReason, close);
      selection = {
        records: [...records],
        version,
        cells,
        table,
        overview: overview(records, root, close),
      };
      container.classList.toggle("compare-two", records.length === 2);
      container.replaceChildren(selection.overview, table);
      showFields(false);
      feedback.replaceChildren();
      pane.hidden = false;
      pane.querySelector("#compare-title").focus();
      loadSources(catalogRequest);
    },
    clear() {
      selection = undefined;
      pane.hidden = true;
      container.replaceChildren();
      feedback.replaceChildren();
    },
  };
}
