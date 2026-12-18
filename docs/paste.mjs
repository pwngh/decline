import { encodeReference, decodeReference } from "./share-inspection.mjs";
import { inspectResponse, inspectionResourceFields } from "./inspect/inspection.mjs";
import * as responses from "./inspect/responses.mjs";
import { loadCatalog } from "./load-catalog.mjs";
import { actions } from "./debugger-data.mjs";

function element(tag, text) {
  const result = document.createElement(tag);
  result.textContent = text;
  return result;
}

function group(container, title, rows) {
  if (!rows.length) return;
  const list = document.createElement("ul");
  for (const [label, detail] of rows) {
    const item = document.createElement("li");
    item.append(element("code", label));
    if (detail) item.append(element("span", detail));
    list.append(item);
  }
  container.append(element("h3", title), list);
}

function signalLabel({field, index, result}) {
  const position = index == null ? "" : " [item " + (index + 1) + "]";
  return field + position + (result.code === undefined ? "" : " = " + JSON.stringify(result.code));
}

function summarizeStops(status, matched) {
  const stops = ["stop", "stop_recurring"].filter(action =>
    matched.some(signal => signal.result.baseAction === action));
  if (stops.length) status.append(" ", element("strong", "Review " + stops.join(" and ") + " below."));
}

// Keep independent stops visible even when the first matched field looks routine.
function showVerdict(container, signals, primary) {
  const receipt = document.createElement("div");
  receipt.className = "paste-verdict";
  if (primary) {
    const heading = element("h3", primary.reason.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()));
    heading.append(element("code", primary.code));
    receipt.append(heading);
  }
  const stops = r => ["stop", "stop_recurring", "pause_customer_transfers"].includes(r.baseAction);
  for (const {result, index} of signals) {
    if (!stops(result) && result.cardStatus !== "retire") continue;
    const alert = document.createElement("div");
    alert.className = "paste-alert";
    const action = stops(result) ? result.baseAction : "retire card";
    const item = index == null ? "" : " · Item " + (index + 1);
    const retire = stops(result) && result.cardStatus === "retire";
    alert.append(element("strong", action.toUpperCase() + " · " + result.code + item),
      element("p", result.processorText + (retire ? " Retire the card." : "")));
    receipt.append(alert);
  }
  if (primary) {
    if (!stops(primary)) {
      const reverify = primary.cardStatus === "reverify" && primary.baseAction !== "reverify_card";
      receipt.append(element("p", actions[primary.baseAction] + (reverify ? " " + actions.reverify_card : "")));
    }
    const source = element("a", "Primary source ↗");
    source.href = primary.sources[0].url;
    source.title = primary.sources[0].quote;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    source.setAttribute("aria-describedby", "external");
    receipt.append(source);
  }
  if (receipt.childElementCount) container.append(receipt);
}

// Label submitted paths independently of interpretation. Values come only from inspectResponse.
function inputPaths(response, binding, resolveField) {
  const paths = new Set();
  let nodes = 0;
  function visit(value, path, depth) {
    if (++nodes > 2048 || depth > 32) throw new Error("response too large");
    if (Array.isArray(value)) {
      if (!value.length && path) paths.add(path);
      for (const item of value) visit(item, path + "[]", depth + 1);
    } else if (value !== null && typeof value === "object") {
      const entries = Object.entries(value);
      if (!entries.length && path) paths.add(path);
      for (const [key, child] of entries) {
        const component = /^[\w-]+$/.test(key) ? (path ? "." : "") + key : "[" + JSON.stringify(key) + "]";
        visit(child, path + component, depth + 1);
      }
    } else {
      const field = resolveField(path);
      if ((value === null || value === "") && binding.extra?.includes(field)) return;
      if (value === null && binding.nullable?.includes(field)) return;
      paths.add(path);
    }
  }
  visit(response, "", 0);
  return [...paths];
}

// Unrecognized XML is displayed by element name only. No markup joins the document.
function xmlPaths(raw, format) {
  if (raw.includes("<!DOCTYPE")) return [];
  const dom = new DOMParser().parseFromString(raw, "application/xml");
  if (dom.getElementsByTagNameNS("*", "parsererror").length) return [];

  const paths = [];
  let nodes = 0;
  function visit(node, ancestors) {
    if (++nodes > 2048 || ancestors.length > 32) throw new Error("response too large");
    const chain = [...ancestors, node];
    if (node.childElementCount) {
      for (const child of node.children) visit(child, chain);
      return;
    }

    let field;
    if (format === "elavon" && chain.length === 2 && chain[0].tagName === "txn" &&
        chain.every(el => !el.namespaceURI)) {
      field = node.localName;
    }
    if (format === "heartland") {
      const [root, body] = chain;
      const soap = ["http://schemas.xmlsoap.org/soap/envelope/", "http://www.w3.org/2003/05/soap-envelope"];
      const wrapped = root.localName === "Envelope" && soap.includes(root.namespaceURI) &&
        body?.localName === "Body" && body.namespaceURI === root.namespaceURI;
      const provider = wrapped ? chain.slice(2) : chain;
      if (provider[0]?.localName === "PosResponse" && provider[1]?.localName === "Ver1.0" &&
          provider.every(el => el.namespaceURI === "http://Hps.Exchange.PosGateway")) {
        const names = provider.slice(2).map(el => el.localName).join("/");
        if (names === "Header/GatewayRspCode") field = "Header.GatewayRspCode";
        if (names === "Transaction/CheckQuery/TransactionStatus") field = "CheckQuery.TransactionStatus";
      }
    }
    paths.push([chain.map(el => el.tagName).join("/"), field]);
  }
  visit(dom.documentElement, []);
  return paths;
}

function unwrappedPath(path, name, binding) {
  const root = path.split(".", 1)[0];
  if (path.startsWith(root + ".") &&
      (root === binding.wrapper || (Object.hasOwn(binding.inspectWrappers ?? {}, root) && binding.inspectWrappers[root]))) {
    return path.slice(root.length + 1);
  }
  switch (name) {
    case "paypal.order": return path.replace(/^purchase_units\[\]\.payments\.(authorizations|captures)\[\]\./, "");
    case "iso8583.response1987": return path.replace(/^fields\./, "");
    case "heartland.gateway":
      return path.replace(/^PosResponse(?:\.|(?=\[))/, "").replace(/^\["Ver1\.0"\]\./, "")
        .replace(/^Transaction\.CheckQuery\./, "CheckQuery.");
    default: return path;
  }
}

function fieldPath(path, name, binding, response) {
  if (name === "braintree.transaction" && Object.hasOwn(response, "transaction")) {
    return path.startsWith("transaction.") ? path.slice("transaction.".length) : undefined;
  }
  const field = unwrappedPath(path, name, binding);
  if (!binding.singletonLists?.length) return field;
  return field.split(".").reduce((parent, part) => {
    const prefix = parent ? parent + "." + part : part;
    return binding.singletonLists.includes(prefix + "[]") ? prefix + "[]" : prefix;
  }, "");
}

function barePair(text) {
  const match = /^([\w.[\]-]+)\s*[:=]\s*(.+)$/u.exec(text);
  if (!match) return;
  let value = match[2].trim();
  if (value.startsWith('"')) {
    try { value = JSON.parse(value); } catch { return; }
  }
  return [match[1], value];
}

function suggestions(pair, binding, fields, lookup) {
  if (!pair) return [];
  const [key, code] = pair;
  return fields.filter(field => field === key || field.endsWith("." + key)).flatMap(field => {
    const result = lookup({ processor: binding.processor, api: binding.api, field, code });
    return result.sources ? [[signalLabel({field, result})]] : [];
  });
}

function renderResponse(container, status, data, name, raw) {
  const text = raw.trim();
  const binding = data.bindings[name];
  const fields = [...new Set([...binding.primary, ...(binding.extra ?? []), ...(binding.requestEnvelope?.fields ?? [])])];
  const { lookup } = data;
  let response = raw;
  let errorPath;
  let eventPath;
  let nestedPath;
  let resourceFields;
  const resolveField = path => {
    if (resourceFields) return resourceFields.get(path);
    if (nestedPath) return path.startsWith(nestedPath + ".") ? path.slice(nestedPath.length + 1) : undefined;
    if (errorPath) return path.startsWith(errorPath + ".") ? "error" + path.slice(errorPath.length) : undefined;
    if (eventPath) return path.startsWith(eventPath + ".") ? path.slice(eventPath.length + 1) : undefined;
    return fieldPath(path, name, binding, response);
  };
  let xml = [];
  let paths = [];
  let pair;
  if (text.startsWith("{")) {
    try {
      response = JSON.parse(text);
      resourceFields = inspectionResourceFields(response, binding);
      errorPath = responses.inspectionErrorPath?.(response, binding.inspectErrorSources);
      eventPath = responses.inspectionEventPath?.(response, binding);
      nestedPath = responses.inspectionNestedPath?.(response, binding);
      paths = inputPaths(response, binding, resolveField);
    } catch {
      status.textContent = "Use a valid JSON object with up to 2,048 items and 32 nested levels.";
      return;
    }
  } else if (binding.format === "form" && text.includes("=")) {
    paths = [...new Set(new URLSearchParams(raw).keys())];
  } else if (["elavon", "heartland"].includes(binding.format) && text.startsWith("<")) {
    try {
      xml = xmlPaths(raw, binding.format);
    } catch {
      status.textContent = "Use XML with up to 2,048 elements and 32 nested levels.";
      return;
    }
  } else if (!(binding.format === "nacha" && raw.startsWith("799"))) {
    pair = barePair(text);
    if (!pair && (!binding.format || binding.format === "iso")) {
      status.textContent = "Paste one JSON response object or one field and value.";
      return;
    }
  }

  const operation = name.split(".")[1];
  const inspected = pair ? null : inspectResponse(data.bindings, lookup, {
    processor: binding.processor, operation, response,
  });
  const signals = inspected?.signals ?? [];
  const matched = signals.filter(s => s.result.sources);
  const unresolved = signals.filter(s => !s.result.sources);
  const matchedFields = new Set(signals.map(s => s.field));
  let unmatched = paths.filter(path => !matchedFields.has(resolveField(path)));

  for (const [path, field] of xml) {
    if (!matchedFields.has(field) && !unmatched.includes(path)) unmatched.push(path);
  }

  // An isolated leaf without its enclosing object can suggest a field, never establish a match.
  if (!signals.length && !pair && typeof response === "object" && Object.keys(response).length === 1) {
    const [key, value] = Object.entries(response)[0];
    if (typeof value === "string" && (key.includes(".") || !fields.includes(key))) pair = [key, value];
  }
  const suggested = suggestions(pair, binding, fields, lookup);
  if (pair) unmatched = suggested.length ? [] : [pair[0]];

  status.textContent = matched.length ? matched.length + (matched.length === 1 ? " matched field." : " matched fields.") :
    suggested.length ? "Possible fields. Confirm the full response path." :
    inspected?.error ? "This response does not match the selected operation." : "No catalog match.";
  if (matched.length && !inspected.primary) status.textContent += " No primary outcome was selected.";
  summarizeStops(status, matched);
  showVerdict(container, matched, inspected?.primary);
  if ((errorPath || nestedPath) && signals.length) {
    container.append(element("p", "Catalog error fields read from " + (errorPath || nestedPath) + "."));
  }
  if (resourceFields && signals.length) {
    const read = [...resourceFields].filter(([, field]) => matchedFields.has(field)).map(([path]) => path);
    container.append(element("p", "Catalog error fields read from " + read.join(", ") + "."));
  }
  if (eventPath && signals.length) {
    container.append(element("p", "Catalog charge fields read from " + eventPath + "."));
  }
  group(container, "Matched fields", matched.map(signal => [
    signalLabel(signal),
    (signal.result === inspected.primary ? "Primary · " : "") + signal.result.reason + " · " + signal.result.baseAction,
  ]));
  group(container, "Unresolved codes", unresolved.map(signal => [
    signalLabel(signal), signal.result.error ? "Invalid for this field." : "Unknown code for this field.",
  ]));
  group(container, "Suggested fields", suggested);
  group(container, "Unmatched fields", unmatched.map(path => [path]));
  const hash = encodeReference(data.catalog, matched);
  if (!hash) return;
  const url = new URL("index.html", import.meta.url);
  url.hash = hash;
  const preview = document.createElement("details");
  preview.append(element("summary", "Preview sanitized example link"),
    element("p", "Partial example. Shares only the matched catalog codes and their item positions."),
    element("code", url.href));
  const copy = element("button", "Copy sanitized example link");
  copy.type = "button";
  const feedback = document.createElement("p");
  feedback.setAttribute("aria-live", "polite");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url.href);
      feedback.textContent = "Sanitized example link copied.";
    } catch {
      feedback.textContent = "Select the preview URL to copy it.";
    }
  });
  preview.append(copy, feedback);
  container.append(preview);
}

export function createPasteView(dialog, back, close) {
  const pane = document.createElement("div");
  pane.className = "paste-layout";
  pane.hidden = true;
  pane.innerHTML = `
    <div class="search-heading">
      <h2 id="paste-title">Paste response</h2>
      <div class="search-tools">
        <button type="button" data-back>Back to search</button>
        <button type="button" data-close aria-label="Close">×</button>
      </div>
    </div>
    <div class="paste-editor">
      <label>Provider and operation<select disabled><option value="">Choose an operation</option></select></label>
      <label>Response<textarea rows="4" spellcheck="false" autocomplete="off"
        autocapitalize="none" aria-describedby="paste-help" placeholder="Paste redacted JSON or one field and value"></textarea></label>
      <div class="search-actions">
        <p class="paste-note" id="paste-help">Stays in this tab. Cleared on close.</p>
        <button type="button" data-inspect disabled>Inspect response</button>
        <button type="button" data-retry hidden>Retry loading catalog</button>
      </div>
    </div>
    <p role="status" class="paste-note"></p><div class="paste-results"></div>`;
  dialog.append(pane);
  const scope = pane.querySelector("select");
  const input = pane.querySelector("textarea");
  const inspect = pane.querySelector("[data-inspect]");
  const retry = pane.querySelector("[data-retry]");
  const status = pane.querySelector("[role=status]");
  const results = pane.querySelector(".paste-results");
  let data;
  let pendingHash;

  function revealOutcome() {
    const outcome = results.querySelector(".paste-verdict") ?? status;
    if (outcome.getBoundingClientRect().bottom > pane.getBoundingClientRect().bottom) {
      status.scrollIntoView({ block: "start" });
    }
  }

  function showShared() {
      if (!pendingHash || !data || pane.hidden) return;
      const signals = decodeReference(data.catalog, pendingHash);
      pendingHash = null;
      status.textContent = signals ? "Partial shared example. Catalog references only." :
        "This example link is invalid or belongs to a different catalog version.";
      if (!signals) return;
      summarizeStops(status, signals);
      showVerdict(results, signals);
      group(results, "Shared catalog fields", signals.map(signal => [
        signalLabel(signal),
        signal.result.processor + " / " + signal.result.api + " · " + signal.result.reason + " · " + signal.result.baseAction,
      ]));
      revealOutcome();
  }

  async function load() {
    if (data) return;
    retry.hidden = true;
    status.textContent = "Loading catalog…";
    try {
      data = await loadCatalog();
      if (scope.options.length === 1) {
        for (const [name, binding] of Object.entries(data.bindings)) {
          if (name === "authorizeNet.status") continue;
          scope.add(new Option(binding.processor + " / " + name.split(".")[1], name));
        }
      }
      scope.disabled = false;
      status.textContent = "";
    } catch {
      status.textContent = "Could not load the catalog.";
      retry.hidden = false;
    }
  }

  function resetResults() {
    results.replaceChildren();
    inspect.disabled = !scope.value || !input.value.trim();
    if (data) status.textContent = "";
  }

  function run() {
    if (inspect.disabled) return;
    results.replaceChildren();
    if (input.value.length > 32768) {
      status.textContent = "Use a response of 32,768 characters or fewer.";
    } else {
      renderResponse(results, status, data, scope.value, input.value);
    }
    revealOutcome();
  }

  pane.querySelector("[data-back]").addEventListener("click", back);
  pane.querySelector("[data-close]").addEventListener("click", close);
  retry.addEventListener("click", async () => { await load(); showShared(); });
  scope.addEventListener("change", resetResults);
  input.addEventListener("input", resetResults);
  inspect.addEventListener("click", run);
  input.addEventListener("keydown", event => {
    if (!event.isComposing && (event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      run();
    }
  });
  return {
    async open(hash) {
      pendingHash = hash;
      pane.hidden = false;
      const loading = load();
      (scope.disabled ? input : scope).focus();
      await loading;
      showShared();
    },
    clear() {
      pendingHash = null;
      input.value = "";
      scope.selectedIndex = 0;
      resetResults();
      pane.hidden = true;
    },
  };
}
