import { actions, demos, operations } from "./debugger-data.mjs";
import { replay, snippetsFor } from "./debugger-code.mjs";

const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
const place = (parent, ...children) => {
  parent.replaceChildren(...children);
  return parent;
};
const btn = (name, act) => {
  const b = el("button", name);
  b.onclick = act;
  return b;
};
const link = (src, text) => {
  const a = el("a", text);
  a.setAttribute("aria-describedby", "external");
  a.href = src;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
};
const press = (n, on) => n.setAttribute("aria-pressed", on);
const human = (s) =>
  s
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase())
    .replace(/^(Avs|Cvv|Cavv|Ach) /, (c) => c.toUpperCase());
const name = (p) =>
  ({
    "authorize.net": "Authorize.net",
    nacha: "Nacha",
    braintree: "Braintree",
    paypal: "PayPal",
    "checkout.com": "Checkout.com",
    worldpay: "Worldpay",
    stripe: "Stripe",
    dwolla: "Dwolla",
    affinipay: "AffiniPay",
    quickbooks: "QuickBooks",
    jpmorgan: "J.P. Morgan",
    iso8583: "ISO 8583",
    nmi: "NMI",
    usaepay: "USAePay",
  })[p] || human(p);
const hazard = (r) => ["stop", "stop_recurring"].includes(r.baseAction);
const fields = (r) =>
  ["cardStatus", "processorDeclineType", "networkDeclineCategory"]
    .filter((k) => r[k])
    .map((k) => k + " " + r[k]);
const short = (r) => name(r.processor) + " · " + r.api + " / " + r.field + " " + r.code;
let revision = 0,
  language = "CLI",
  checkoutOnly = false,
  snippets = {},
  demoIndex,
  engine;
// Only live input needs the full catalog. Demos never trigger a catalog fetch.
const load = async () => {
  if (!engine) {
    // A failed dynamic import is cached for the lifetime of the document.
    if (!navigator.onLine) throw new Error("Open the catalog before going offline.");
    const [m, i] = await Promise.all([
      import("./load-catalog.mjs"),
      import("./inspect/inspection.mjs"),
    ]);
    const d = await m.loadCatalog();
    const inspect = (args) => i.inspectResponse(d.bindings, d.lookup, args);
    engine = {
      ...d,
      inspect,
      detect: (raw) => i.detectOperationAndInspect(d.bindings, inspect, raw),
    };
  }
  $("offline").disabled = true;
  $("offline").textContent = "Ready offline in this tab";
  return engine;
};
$("offline").onclick = async () => {
  $("offline").textContent = "Loading catalog…";
  try {
    await load();
  } catch {
    $("offline").textContent = navigator.onLine
      ? "Catalog unavailable. Reload this page"
      : "Catalog unavailable. Reconnect and retry";
  }
};
const copy = async (button, text) => {
  const old = (button.dataset.label ??= button.textContent);
  clearTimeout(button.timer);
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Copied";
  } catch {
    if (button.id === "copy") {
      const range = document.createRange();
      range.selectNodeContents($("out"));
      const selected = window.getSelection();
      selected.removeAllRanges();
      selected.addRange(range);
      button.textContent = "Use system copy";
    } else button.textContent = "Clipboard unavailable";
  }
  button.timer = setTimeout(() => (button.textContent = old), 1400);
};
function showLang() {
  $("out").textContent = snippets[language] || "";
  $("server-start").hidden = language !== "curl";
  $("cli-start").hidden = language !== "CLI" || !checkoutOnly;
  const help = {
    CLI: checkoutOnly
      ? "Run from the 0.74.0 checkout · Node 22.12+"
      : "Published CLI 0.73.0 · Node 22.12+ · No server needed",
    curl: "Terminal 2 · Send the request",
    JavaScript: "Node 22.12+ · Save as example.mjs",
    Python: "Run with the decline package installed",
    PHP: "Save beside the Composer vendor directory",
    MCP: "Send through an initialized MCP client",
  };
  $("how").textContent = help[language];
  for (const b of $("lang").children) press(b, b.textContent === language);
}
for (const lang of ["CLI", "curl", "JavaScript", "Python", "PHP", "MCP"])
  $("lang").append(
    btn(lang, () => {
      language = lang;
      showLang();
    }),
  );
$("copy").onclick = () => copy($("copy"), $("out").textContent);
function code(args, checkout = false) {
  checkoutOnly = checkout;
  $("codebox").open = false;
  $("codebox").hidden = !args;
  snippets = args ? snippetsFor(args, checkout) : {};
  showLang();
}
function selectDemo(i) {
  document.querySelectorAll("[data-demo]").forEach((b) => press(b, +b.dataset.demo === i));
}
function reset(msg, keepDemo = false) {
  // A pending catalog read must not repopulate a cleared or edited result.
  ++revision;
  if (!keepDemo) {
    demoIndex = null;
    selectDemo(-1);
  }
  code(null);
  $("input-error").textContent = "";
  $("slip").replaceChildren();
  if (msg) $("slip").append(el("p", msg));
  $("hits").hidden = true;
  $("hits").replaceChildren();
}
// A draft lives only in the textarea. Closing the editor must never revive a stale result.
const hasDraft = () => !$("slip").querySelector(".ticket") && ($("raw").value || $("op").value);
let editorOpener, previousDemo, inspecting;
function showEditor(opener) {
  if (!$("editor").hidden) return closeEditor();
  $("editor").hidden = false;
  $("compose").setAttribute("aria-expanded", "true");
  $("view")?.setAttribute("aria-expanded", "true");
  editorOpener = opener;
  $("raw").focus();
}
function hideEditor() {
  $("editor").hidden = true;
  $("compose").setAttribute("aria-expanded", "false");
  $("view")?.setAttribute("aria-expanded", "false");
  editorOpener = null;
  previousDemo = null;
}
function closeEditor() {
  const opener = editorOpener;
  const restore = previousDemo;
  hideEditor();
  if (restore != null) demo(restore);
  else if (hasDraft()) {
    reset(
      inspecting === revision
        ? "Inspection cancelled."
        : "Draft in this tab. Inspect to see a result.",
    );
    $("slip").append(editButton());
  } else if (!$("slip").querySelector(".ticket")) clearInput();
  (opener?.isConnected ? opener : $("compose")).focus();
}
$("compose").onclick = () => {
  if (!$("editor").hidden) return closeEditor();
  previousDemo = demoIndex;
  if (!hasDraft()) clearInput();
  showEditor($("compose"));
};
$("close-editor").onclick = closeEditor;
$("editor").onkeydown = (e) => {
  if (e.key === "Escape") closeEditor();
};

function detail(r) {
  return place(
    el("div", null, "line"),
    r.code + "  ",
    el("strong", r.reason),
    " → ",
    el("strong", r.baseAction),
  );
}
function evidence(signals) {
  const more = el("details", null, "evidence");
  more.append(el("summary", "Details"));
  for (const signal of signals) {
    const { result: r, field } = signal;
    const section = el("div");
    section.append(el("code", (r.baseAction ? short(r) : field) + itemLabel(signal)));
    if (r.baseAction) {
      section.append(detail(r), el("p", r.processorText), el("code", fields(r).join(" · ")));
      for (const s of r.sources)
        section.append(link(s.url, s.checkedAt + " · “" + s.quote + "” ↗"));
    } else section.append(el("p", "Unmapped value withheld."));
    more.append(section);
  }
  return more;
}
const itemLabel = (s) => (s?.index == null ? "" : " · Item " + (s.index + 1));
const blocksPayment = (r) => hazard(r) || r.baseAction === "pause_customer_transfers";
const warning = (r) => blocksPayment(r) || r.cardStatus === "retire";

function alertRow(signal) {
  const r = signal.result;
  const verb = blocksPayment(r) ? r.baseAction : "retire card";
  let msg = r.processorText;
  if (blocksPayment(r) && r.cardStatus === "retire") msg += " Retire the card.";
  return place(
    el("div", null, "alert"),
    el("b", verb.toUpperCase() + " · " + r.code + itemLabel(signal)),
    el("p", msg),
  );
}
function editButton() {
  const view = btn(demoIndex == null ? "Edit input" : "View JSON", (e) =>
    showEditor(e.currentTarget),
  );
  view.id = "view";
  view.setAttribute("aria-controls", "editor");
  view.setAttribute("aria-expanded", String(!$("editor").hidden));
  return view;
}
function outcome(primary, signal) {
  const title = el("div", null, "outcome");
  title.append(el("h2", primary ? human(primary.reason) : "Outcome unresolved"));
  if (primary)
    title.append(
      el(
        "code",
        primary.code + itemLabel(signal),
        primary.code.length < 6 && signal.index == null ? "short" : "",
      ),
    );
  return title;
}

function nextStep(target, primary) {
  // These two captions only repeat the heading. Keep the full text in Details.
  const redundant =
    (primary.processor === "authorize.net" &&
      primary.field === "transactionResponse.responseCode" &&
      primary.code === "4") ||
    (primary.processor === "braintree" &&
      primary.field === "processorResponseCode" &&
      primary.code === "2001");
  if (!warning(primary) && !redundant) target.append(el("p", primary.processorText, "explanation"));
  if (blocksPayment(primary)) return;
  let step = actions[primary.baseAction];
  if (primary.cardStatus === "reverify" && primary.baseAction !== "reverify_card")
    step += " " + actions.reverify_card;
  target.append(place(el("div", null, "next"), el("strong", "Next step"), el("p", step)));
}

function supportingSignal(signal, primary) {
  const r = signal.result;
  if (warning(r)) return;
  // The generic Stripe envelope adds no explanation to a specific decline.
  if (
    primary?.field === "error.decline_code" &&
    r.processor === "stripe" &&
    ((r.field === "error.type" && r.code === "card_error") ||
      (r.field === "error.code" && r.code === "card_declined"))
  )
    return;

  const label = human(r.reason) + " · " + r.code + itemLabel(signal);
  // Keep conflicting advice as evidence, never as an instruction to reuse a retired card.
  const conflict = primary?.cardStatus === "retire" && r.field === "error.advice_code";
  const text = conflict
    ? "See Details for the issuer advice. Do not reuse the retired card."
    : r.processorText;
  return place(el("div", null, "signal"), el("strong", label), el("p", text));
}

function render(report, args, extra) {
  const target = $("slip"),
    primary = report.primary;
  const known = report.signals.filter((s) => s.result.baseAction);
  const missing = report.signals.length - known.length;
  const ticket = el("div", null, "ticket");
  const provider = name(report.processor);
  const scope =
    demoIndex != null
      ? "Example"
      : (report.operation || report.api).replace(/([a-z])([A-Z])/g, "$1 $2");
  place(target, ticket);
  // The published CLI cannot yet see these secondary stop instructions.
  const needsCheckout = known.some(
    ({ result: r }) =>
      (r.processor === "stripe" && r.field === "error.advice_code") ||
      (r.processor === "checkout.com" && r.field.startsWith("processing.")),
  );
  code(args, needsCheckout);
  if (!known.length) {
    ticket.append(el("strong", provider), el("span", scope));
    target.append(
      el("h2", "No catalog match"),
      el("p", "Check the operation and exact string codes. No retry decision."),
      editButton(),
    );
    return;
  }
  // Live results share object identity. Precomputed examples round-trip through JSON.
  const main =
    primary &&
    (known.find((s) => s.result === primary) ??
      known.find(({ result: r }) => r.field === primary.field && r.code === primary.code));
  const mapped = known.map((s) => s.result);
  const secondary = known.filter((s) => s !== main);
  const source = (primary || mapped[0]).sources[0];
  const publisher = link(source.url, provider + " ↗");
  publisher.title = "“" + source.quote + "”";
  publisher.setAttribute("aria-label", provider + " source");
  ticket.append(place(el("strong", null, "refs"), publisher), el("span", scope));
  if (report.api && !report.operation) target.append(el("code", primary.field, "scope"));
  target.append(outcome(primary, main));
  if (!primary) target.append(el("p", "No primary outcome. Review each signal before acting."));
  // Stops can come from any field, including multiple items on the same payment.
  for (const s of known) if (warning(s.result)) target.append(alertRow(s));
  if (missing)
    target.append(
      el(
        "p",
        missing + " unmapped signal" + (missing === 1 ? "" : "s") + ". Values withheld.",
        "notice",
      ),
    );
  if (primary) nextStep(target, primary);
  for (const s of secondary) {
    const row = supportingSignal(s, primary);
    if (row) target.append(row);
  }
  if (!mapped.some(hazard))
    target.append(el("p", "This result does not authorize a retry.", "caution"));
  if (extra) {
    const alt = extra.report.primary;
    target.append(
      btn("Compare " + alt.code + " · " + human(alt.reason) + " →", () =>
        demo(alt.code === "R11" ? 4 : 3),
      ),
    );
  }
  if (needsCheckout)
    target.append(
      el(
        "p",
        "This advice requires decline 0.74.0 or later. Check the installed dataVersion.",
        "caution",
      ),
    );
  if (!args)
    target.append(
      el("p", "Copy disabled. A complete catalog-only example could not be verified.", "caution"),
    );
  const brief = el("div", null, "brief");
  brief.append(evidence(report.signals));
  if ($("raw").value) brief.append(editButton());
  if (args && !missing)
    brief.append(
      btn("Copy incident", (e) => copy(e.currentTarget, incident(report, mapped, secondary))),
    );
  target.append(brief);
}
function incident({ primary, processor }, mapped, secondary) {
  const lines = [
    primary
      ? short(primary) +
        " → " +
        primary.reason +
        " / " +
        primary.baseAction +
        (primary.cardStatus === "retire" ? " / retire card" : "")
      : name(processor) + " · outcome unresolved",
  ];
  lines.push(
    secondary
      .map(
        ({ result: r }) =>
          r.field +
          " " +
          r.code +
          " → " +
          r.reason +
          " / " +
          r.baseAction +
          (r.cardStatus === "retire" ? " / retire card" : ""),
      )
      .join(" · ") || "Check the cited guidance. Never infer retry permission.",
  );
  lines.push(
    "decline " +
      mapped[0].dataVersion +
      " · " +
      [...new Set(mapped.map((r) => r.sources[0].url))].join(" "),
  );
  return lines.join("\n");
}
function demo(i) {
  hideEditor();
  const { input, report } = demos[i];
  ++revision;
  $("hits").hidden = true;
  $("hits").replaceChildren();
  $("f").value = "";
  $("raw").value = JSON.stringify(input.response, null, 2);
  // Explicit routing also lets people edit a Nacha example and inspect it again.
  demoIndex = i;
  $("op").value = input.processor + " " + input.operation;
  selectDemo(Math.min(3, i));
  const compare = { 3: 4, 4: 3 };
  render(report, input, demos[compare[i]]);
}
for (const [p, o] of operations) $("op").add(new Option(name(p) + " / " + o, p + " " + o));
for (const b of document.querySelectorAll("[data-demo]")) b.onclick = () => demo(+b.dataset.demo);
function scoped(r) {
  return { processor: r.processor, api: r.api, field: r.field, code: r.code };
}
function lookup(r, selected = false) {
  reset("");
  $("f").value = r.code;
  if (selected) $("f").focus();
  $("raw").value = "";
  $("op").value = "";
  render({ processor: r.processor, api: r.api, primary: r, signals: [{ result: r }] }, scoped(r));
}
function inputError(message) {
  reset("");
  $("input-error").textContent = message;
  $("input-error").scrollIntoView({ block: "nearest" });
}
async function inspect() {
  const raw = $("raw").value;
  previousDemo = null;
  const scope = $("op").value;
  reset("Reading local catalog…", true);
  const n = revision;
  try {
    if (!raw.trim() || raw.length > 32768)
      return inputError("Use a redacted response up to 32,768 characters.");
    const [processor, operation] = scope.split(" ");
    let response;
    try {
      response = JSON.parse(raw);
    } catch {
      if (!processor)
        return inputError("Use JSON for auto-detection, or choose the wire format’s operation.");
      response = raw;
    }
    inspecting = n;
    const d = await load();
    if (n !== revision) return;
    inspecting = null;
    const report = processor ? d.inspect({ processor, operation, response }) : d.detect(response);
    if (report.error)
      return inputError("No single match. Choose the operation and check your response.");
    if (report.signals.length > 64)
      return inputError("Too many signals. Split this response into smaller parts.");
    const args = replay(d.inspect, report);
    hideEditor();
    render(report, args);
    $("slip").focus();
  } catch {
    if (n === revision)
      inputError("Cannot inspect. Check the input and reconnect to load the catalog.");
  }
}
$("go").onclick = inspect;
function clearInput() {
  reset("");
  $("raw").value = "";
  $("f").value = "";
  $("op").value = "";
}
$("clear").onclick = () => {
  previousDemo = null;
  clearInput();
  $("raw").focus();
};
$("op").onchange = () => {
  previousDemo = null;
  reset("Inspect again for this operation.");
};
$("raw").oninput = () => {
  previousDemo = null;
  reset("");
  $("f").value = "";
};
$("raw").onkeydown = (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    inspect();
  }
};
$("f").oninput = async () => {
  hideEditor();
  const val = $("f").value,
    box = $("hits");
  $("raw").value = "";
  $("op").value = "";
  reset("");
  if (!val) return demo(0);
  if (val.length > 128) return reset("Enter a code up to 128 characters.");
  const n = revision;
  box.hidden = false;
  box.textContent = "Looking up code…";
  try {
    const d = await load();
    if (n !== revision) return;
    const hits = Object.keys(d.catalog.entriesByScope)
      .map((s) => {
        const [processor, api, field] = s.split("|");
        return d.lookup({ processor, api, field, code: val });
      })
      .filter((r) => r.baseAction);
    place(
      box,
      ...hits.map((r) =>
        place(
          btn("", () => lookup(r, true)),
          el("strong", name(r.processor)),
          " · " + human(r.reason),
          el("code", r.api + " / " + r.field),
        ),
      ),
    );
    if (!hits.length) box.textContent = "No exact match. Use / for full search.";
    if (hits.length === 1) lookup(hits[0]);
  } catch {
    if (n === revision) box.textContent = "Catalog unavailable. Try again.";
  }
};
$("f").onkeydown = (e) => {
  if (e.key === "Escape") $("hits").hidden = true;
  if (!$("hits").hidden && e.key === "ArrowDown") $("hits").querySelector("button")?.focus();
  if (!$("hits").hidden && e.key === "Enter" && $("hits").childElementCount === 1)
    $("hits").firstChild.click();
};
$("hits").onkeydown = (e) => {
  if (e.key === "Escape") {
    $("hits").hidden = true;
    $("f").focus();
  }
  if (["ArrowUp", "ArrowDown"].includes(e.key)) {
    e.preventDefault();
    const next =
      e.key === "ArrowUp" ? e.target.previousElementSibling || $("f") : e.target.nextElementSibling;
    next?.focus();
  }
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".finder")) $("hits").hidden = true;
});
addEventListener("pagehide", () => {
  hideEditor();
  $("raw").value = "";
  $("f").value = "";
  reset("Choose an example.");
});
demo(0);
document.documentElement.classList.add("ready");
