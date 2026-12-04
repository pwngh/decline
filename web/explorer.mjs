import { lookupIn } from "/lookup.mjs";

const el = id => document.getElementById(id);
const catalog = JSON.parse(el("catalog").textContent);
const processor = el("processor"), field = el("field"), code = el("code");
const copyButtons = [...document.querySelectorAll("[data-copy]")];
const example = {processor: "authorize.net", api: "json", field: "transactionResponse.responseCode"};
const copyText = {endpoint: "", curl: "", raw: ""};
let codeIsAutomatic = true;
let rangeOptions = [];
let exactCodes = new Set();

function source() {
  return catalog.processors[processor.selectedIndex];
}

function selectField() {
  const current = source();
  field.replaceChildren(new Option("Choose a field", ""));
  for (const name of Object.keys(current?.fields ?? {})) field.add(new Option(name, name));
  field.value = Object.hasOwn(current?.fields ?? {}, example.field)
    ? example.field : Object.keys(current?.fields ?? {})[0] ?? "";
  suggestCodes();
}

function suggestCodes() {
  const current = source();
  const matches = catalog.entries.filter(row => row.processor === current?.processor && row.api === current?.api && row.field === field.value);
  rangeOptions = [];
  exactCodes = new Set(matches.filter(row => !row.codeRange).map(row => row.code));
  el("known-codes").replaceChildren(...matches.map(row => {
    if (!row.codeRange) return new Option(row.processorText, row.code);
    const { first, last } = row.codeRange;
    const option = new Option(`${first}–${last} · ${row.processorText}`, first);
    rangeOptions.push({ first, last, option });
    return option;
  }));
  const first = matches.find(row => row.reason === "held_for_review" || row.code.toLowerCase() === "insufficient_funds") ?? matches[0];
  const input = {processor: current?.processor, api: current?.api, field: field.value};
  const miss = ["04", "99", "I99998", "R99", "ZZ", "Z", "future_decline", "9999"].find(value =>
    lookupIn(catalog, {...input, code: value}).reason === "unknown" && !matches.some(row => row.code === value));
  const second = miss ? {reason: "unknown", code: miss} : matches.find(row => row !== first);
  for (const [id, row] of [["match-example", first], ["miss-example", second]]) {
    const button = el(id);
    button.disabled = !row;
    button.dataset.code = row?.code ?? "";
    button.textContent = row ? reasonTitle(row.reason) + " · " + row.code : "No example";
  }
}

const words = value => value.replaceAll("_", " ");
const title = value => words(value).replace(/^./, char => char.toUpperCase());
const reasonTitle = reason => reason === "call_issuer" ? "Issuer referral" : title(reason);
const plaidStatusSteps = {
  institution_unavailable: "Check the institution’s service status before requesting bank data again.",
  verification_pending: "Check the account’s verification status before requesting Auth data again."
};
const actions = {
  complete_authentication: "Let the cardholder complete authentication in the secure payment flow.",
  follow_reader_prompts: "Guide the cardholder through the payment reader’s prompts.",
  call_issuer: "Contact the bank that issued the card.",
  check_status_first: "Check the status of the original request or transaction before taking further action.",
  fix_merchant_setup: "Check the merchant integration and configuration.",
  fix_request: "Correct the indicated issue in the request.",
  ask_new_bank: "Ask the customer to choose a different bank account in the secure payment flow.",
  ask_new_card: "Ask the customer for an up-to-date payment card.",
  reconnect_bank: "Ask the account holder to complete the secure bank-linking flow.",
  reverify_card: "Ask the customer to verify the card details through the secure payment form.",
  await_consent: "Wait for the payer to approve the payment in the checkout flow specified for this order.",
  inspect_response: "Read the detailed response to determine the outcome and next step.",
  no_action: "No corrective action is needed for this response.",
  contact_customer: "Contact the customer through your usual payment support channel.",
  pause_customer_transfers: "Pause transfers involving this customer and review the customer’s current account status.",
  stop_recurring: "Stop recurring payments covered by this instruction.",
  review_dispute: "Review the case with the payment provider and follow its dispute process.",
  treat_as_dispute: "Review the disputed debit with your bank before taking collection action.",
  stop: "Stop this payment attempt."
};

function render(submitted = false) {
  for (const { first, last, option } of rangeOptions) {
    const prefix = code.value;
    const padded = prefix.padEnd(first.length, "0");
    const candidate = padded < first ? first : padded;
    option.value = /^[0-9]*$/.test(prefix) && candidate.length === first.length &&
      candidate.startsWith(prefix) && candidate <= last ? candidate : first;
    option.disabled = exactCodes.has(option.value);
  }
  const current = source();
  const input = {processor: current?.processor, api: current?.api, field: field.value, code: code.value};
  const result = lookupIn(catalog, input);
  const empty = !submitted && (!field.value || code.value === "");
  const state = empty ? "empty" : result.error ? "invalid" : result.sources ? "match" : "unknown";
  const hasURL = state === "match" || state === "unknown";
  const status = {empty:"Awaiting input",invalid:"400 Bad Request",match:"200 OK",unknown:"404 Not Found"};
  el("result").dataset.state = state;
  el("status").textContent = status[state];
  field.setAttribute("aria-invalid", String(!field.value && !empty));
  code.setAttribute("aria-invalid", String(state === "invalid" && !!field.value));

  const declineType = result.processorDeclineType ? ` · ${title(result.processorDeclineType)} decline` : "";
  el("result-title").textContent = state === "match" ? reasonTitle(result.reason) + declineType
    : state === "unknown" ? "Code not in catalog" : state === "invalid" ? "Check the request" : "Awaiting input";
  el("summary").textContent = state === "match" ? result.processorText
    : state === "unknown" ? `There is no entry for “${result.code}” in the selected field.`
    : !field.value ? "Choose the field that supplied the code." : "Enter a valid code for the selected response field.";
  el("action-title").textContent = state === "match" ? "Next step · " + title(result.audience) : "Next step";
  const statusStep = result.processor === "plaid" && result.baseAction === "check_status_first" ? plaidStatusSteps[result.reason] : undefined;
  const consentStep = result.processor === "authorize.net" && result.baseAction === "await_consent"
    ? "If the payer has yet to reach PayPal, direct them to the secure checkout URL from the original response. Then wait for their consent."
    : undefined;
  el("action").textContent = state === "match" ? statusStep ?? consentStep ?? actions[result.baseAction] ?? title(result.baseAction)
    : state === "unknown" ? "Check the field and exact code in the original response." : "Complete the request to see a next step.";

  el("sandbox").textContent = result.tested ? "Tested in " + result.tested.sandbox + " on " + result.tested.date + "." : "";
  const sources = el("sources");
  sources.replaceChildren();
  for (const ref of result.sources ?? []) {
    const link = document.createElement("a");
    link.href = ref.url;
    link.textContent = `“${ref.quote}”`;
    const checked = document.createElement("time");
    checked.dateTime = ref.checkedAt;
    checked.textContent = `Checked ${ref.checkedAt}`;
    const li = document.createElement("li");
    li.append(link, " · ", checked);
    sources.append(li);
  }
  if (!sources.childElementCount) {
    const li = document.createElement("li");
    li.textContent = state === "unknown" ? "No published source for this lookup." : "Sources appear with a match.";
    sources.append(li);
  }

  const segment = part => encodeURIComponent(part).replaceAll("'", "%27");
  copyText.endpoint = hasURL ? location.origin + "/v1/" + [input.processor, input.api, input.field, input.code].map(segment).join("/") : "";
  copyText.curl = hasURL ? `curl -sS '${copyText.endpoint}'` : "";
  copyText.raw = empty ? "" : JSON.stringify(result, null, 2);
  el("endpoint").textContent = copyText.endpoint || "Enter a valid lookup.";
  el("curl").textContent = copyText.curl || "Enter a valid lookup.";
  el("raw").textContent = copyText.raw || "Awaiting input.";
  for (const button of copyButtons) {
    button.disabled = !copyText[button.dataset.copy];
    button.textContent = button.dataset.label;
  }
  el("feedback").textContent = "";
}

for (const button of copyButtons) {
  button.dataset.label = button.textContent;
  button.addEventListener("click", async () => {
    const key = button.dataset.copy, value = copyText[key];
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      if (value !== copyText[key]) return;
      button.textContent = "Copied";
      el("feedback").textContent = button.getAttribute("aria-label").replace("Copy", "Copied");
    } catch {
      if (value !== copyText[key]) return;
      const range = document.createRange();
      range.selectNodeContents(el(key));
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Selected";
      el("feedback").textContent = "Text selected. Use your device’s copy command.";
    }
  });
}

el("version").textContent = "v" + catalog.dataVersion;
for (const row of catalog.processors) processor.add(new Option(`${row.processor} · ${row.api.toUpperCase()}`, row.processor));
processor.addEventListener("change", () => {
  selectField();
  if (codeIsAutomatic || code.value === "") {
    code.value = el("match-example").dataset.code;
    codeIsAutomatic = true;
  }
  render();
});
field.addEventListener("change", () => { suggestCodes(); render(); });
code.addEventListener("input", () => {
  codeIsAutomatic = false;
  render();
});
// A text input would otherwise strip line breaks and turn a pasted value into a different code.
function rejectMultiline(event, text) {
  if (text && /[\r\n]/.test(text)) {
    event.preventDefault();
    code.value = "";
    render(true);
  }
}
code.addEventListener("paste", event => rejectMultiline(event, event.clipboardData?.getData("text/plain")));
code.addEventListener("beforeinput", event => rejectMultiline(event, event.data ?? event.dataTransfer?.getData("text/plain")));
for (const button of document.querySelectorAll(".example")) {
  button.addEventListener("click", () => {
    code.value = button.dataset.code;
    codeIsAutomatic = false;
    render();
  });
}
el("lookup").addEventListener("submit", event => {
  event.preventDefault();
  render(true);
  el("result").focus();
});
const initial = catalog.processors.findIndex(row => row.processor === example.processor && row.api === example.api);
if (initial >= 0) processor.selectedIndex = initial;
selectField();
code.value = el("match-example").dataset.code;
render();
