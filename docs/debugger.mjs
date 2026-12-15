import { demos, operations } from "./debugger-data.mjs";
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
const human = (s) => s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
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
  })[p] || p;
const hazard = (r) => ["stop", "stop_recurring"].includes(r.baseAction);
const fields = (r) =>
  ["cardStatus", "processorDeclineType", "networkDeclineCategory"]
    .filter((k) => r[k])
    .map((k) => k + " " + r[k]);
const cited = (r) => link(r.sources[0].url, "“" + r.sources[0].quote + "” ↗");
const short = (r) => name(r.processor) + " · " + r.api + " / " + r.field + " " + r.code;
let revision = 0,
  language = "JavaScript",
  snippets = {},
  demoScope = "",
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
  for (const b of $("lang").children) press(b, b.textContent === language);
}
for (const lang of ["JavaScript", "Python", "PHP", "curl", "MCP"])
  $("lang").append(
    btn(lang, () => {
      language = lang;
      showLang();
    }),
  );
$("copy").onclick = () => copy($("copy"), $("out").textContent);
function code(args) {
  $("codebox").hidden = !args;
  snippets = args ? snippetsFor(args) : {};
  showLang();
}
function selectDemo(i) {
  document.querySelectorAll("[data-demo]").forEach((b) => press(b, +b.dataset.demo === i));
}
function reset(msg, keepDemo = false) {
  // A pending catalog read must not repopulate a cleared or edited result.
  ++revision;
  if (!keepDemo) {
    demoScope = "";
    selectDemo(-1);
  }
  code(null);
  place($("slip"), el("p", msg));
  $("hits").hidden = true;
  $("hits").replaceChildren();
}
function references(rows) {
  const refs = el("div", null, "refs");
  refs.append("Sources · ");
  for (const r of rows) refs.append(cited(r), " ");
  return refs;
}
function detail(r) {
  return place(
    el("div", null, "line"),
    r.code + "  ",
    el("strong", r.reason),
    " → ",
    el("strong", r.baseAction),
  );
}
function render(report, args, extra) {
  const target = $("slip"),
    primary = report.primary;
  const mapped = report.signals.filter((s) => s.result.baseAction).map((s) => s.result);
  const missing = report.signals.length - mapped.length;
  const secondary = mapped.filter((r) => r.field !== primary?.field || r.code !== primary?.code);
  const stops = mapped.filter(hazard);
  const risks = mapped.filter(
    (r) => r.cardStatus === "retire" || r.baseAction === "pause_customer_transfers",
  );
  const brief = el(
    "div",
    name(report.processor) + " / " + (report.operation || report.api),
    "brief",
  );
  place(target, brief);
  if (!mapped.length) {
    target.append(
      el("h2", "No catalog match"),
      el("p", "Check the operation and exact string codes. No retry decision."),
    );
    code(null);
    return;
  }
  if (report.api && !report.operation) target.append(el("code", primary.field, "line"));
  const body = el("div");
  if (primary) {
    body.append(el("h2", human(primary.reason)), detail(primary));
  } else
    body.append(
      el("h2", "Outcome unresolved"),
      el("p", "No primary. Review each signal before acting."),
    );
  target.append(body);
  for (const r of [...new Set([...stops, ...risks])]) {
    const verb =
      hazard(r) || r.baseAction === "pause_customer_transfers" ? r.baseAction : "retire card";
    let msg = r.processorText;
    if (verb !== "retire card" && r.cardStatus === "retire") msg += " Retire the card.";
    target.append(
      place(
        el("div", null, "alert"),
        el("i", "!"),
        place(el("div"), el("b", verb.toUpperCase() + " · " + r.code), el("p", msg)),
      ),
    );
  }
  if (primary) target.append(el("div", fields(primary).join("  ·  "), "line"));
  for (const r of secondary) if (!stops.includes(r)) target.append(detail(r));
  if (missing) target.append(el("p", missing + " unmapped signal(s). Values withheld."));
  if (!stops.length) target.append(el("p", "An empty stop list never authorizes a retry.", "line"));
  if (extra) {
    const alt = extra.report.primary;
    target.append(
      btn("Compare " + alt.code + " · " + human(alt.reason) + " →", () =>
        demo(alt.code === "R11" ? 4 : 3),
      ),
      el("p", alt.processorText),
    );
  }
  target.append(references(mapped));
  const more = el("details");
  more.append(el("summary", "Field context and evidence"));
  for (const r of mapped) {
    more.append(
      el("code", short(r)),
      detail(r),
      el("p", r.processorText),
      el("code", fields(r).join(" · ")),
    );
    for (const s of r.sources)
      more.append(place(el("p"), link(s.url, s.checkedAt + " · “" + s.quote + "” ↗")));
  }
  if (mapped.some((r) =>
    (r.processor === "stripe" && r.field === "error.advice_code") ||
    (r.processor === "checkout.com" && r.field.startsWith("processing.")),
  )) {
    target.append(el("p", "This advice requires decline 0.74.0 or later. Check the installed dataVersion."));
  }
  target.append(more);
  const lines = [
    primary
      ? short(primary) +
        " → " +
        primary.reason +
        " / " +
        primary.baseAction +
        (primary.cardStatus === "retire" ? " / retire card" : "")
      : name(report.processor) + " · outcome unresolved",
  ];
  lines.push(
    secondary
      .map(
        (r) =>
          r.field +
          " " +
          r.code +
          " → " +
          r.reason +
          " / " +
          r.baseAction +
          (r.cardStatus === "retire" ? " / retire card" : ""),
      )
      .join(" · ") + (missing ? " [unmapped signals withheld]" : "") ||
      "Check the cited guidance. Never infer retry permission.",
  );
  lines.push(
    "decline " +
      mapped[0].dataVersion +
      " · " +
      [...new Set(mapped.map((r) => r.sources[0].url))].join(" "),
  );
  if (args && !missing)
    brief.append(btn("Copy incident", (e) => copy(e.currentTarget, lines.join("\n"))));
  code(args);
}
function demo(i) {
  const { input, report } = demos[i];
  ++revision;
  $("hits").hidden = true;
  $("hits").replaceChildren();
  $("f").value = "";
  $("raw").value = JSON.stringify(input.response, null, 2);
  // Nacha return codes need explicit routing, even in the trusted demo.
  // Keep its scope separate from the operation chosen for a live paste.
  demoScope = input.processor + " " + input.operation;
  $("op").value = "";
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
async function inspect() {
  const raw = $("raw").value;
  const scope = $("op").value || demoScope;
  reset("Reading local catalog…", true);
  const n = revision;
  try {
    if (!raw.trim() || raw.length > 32768)
      return reset("Use a redacted response up to 32,768 characters.");
    const [processor, operation] = scope.split(" ");
    let response;
    try {
      response = JSON.parse(raw);
    } catch {
      if (!processor)
        return reset("Use JSON for auto-detection, or choose the wire format’s operation.");
      response = raw;
    }
    const d = await load();
    if (n !== revision) return;
    const report = processor ? d.inspect({ processor, operation, response }) : d.detect(response);
    if (report.error)
      return reset("No single match. Choose the operation and check your response.");
    if (report.signals.length > 64)
      return reset("Too many signals. Split this response into smaller parts.");
    const args = replay(d.inspect, report);
    render(report, args);
    if (!args && report.signals.length)
      $("slip").append(
        el("p", "Copy disabled. A complete catalog-only example could not be verified."),
      );
  } catch {
    if (n === revision) reset("Cannot inspect. Check the input and reconnect to load the catalog.");
  }
}
$("go").onclick = inspect;
$("clear").onclick = () => {
  reset("Paste a redacted response or try an example.");
  $("raw").value = "";
  $("f").value = "";
  $("op").value = "";
  $("raw").focus();
};
$("op").onchange = () => reset("Inspect again for this operation.");
$("raw").oninput = () => {
  reset("Ready to inspect. Omit payment and customer details.");
  $("f").value = "";
};
$("raw").onkeydown = (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    inspect();
  }
};
$("f").oninput = async () => {
  const val = $("f").value,
    box = $("hits");
  $("raw").value = "";
  $("op").value = "";
  reset("Choose an exact match. Field and API matter.");
  if (!val) return;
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
    place(box, ...hits.map((r) => btn(short(r) + " · " + r.reason, () => lookup(r, true))));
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
  $("raw").value = "";
  $("f").value = "";
  reset("Choose an example.");
});
demo(0);
document.documentElement.classList.add("ready");
