import { runExample } from "./examples/run.mjs";

function jsonCode(value) {
  const code = document.createElement("code");
  const json = JSON.stringify(value, null, 2);
  // Tokenize the serialized text so escaping, whitespace and punctuation survive copying.
  const tokens = /"(?:\\.|[^"\\])*"|true|false|null|-?\d+(?:\.\d+)?(?:e[+-]?\d+)?/gu;
  let end = 0;
  let urlValue = false;
  for (const match of json.matchAll(tokens)) {
    const [text] = match;
    code.append(json.slice(end, match.index));
    end = match.index + text.length;
    const isString = text.startsWith('"');
    const isKey = isString && json[end] === ":";
    const token = document.createElement("span");
    if (isKey) {
      token.className = "tok-name";
    } else if (isString) {
      token.className = "tok-string";
    } else {
      token.className = "tok-value";
    }
    if (urlValue && /^"https?:\/\//iu.test(text)) {
      const link = document.createElement("a");
      link.href = JSON.parse(text);
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.className = "json-source";
      link.setAttribute("aria-describedby", "external");
      link.textContent = text.slice(1, -1);
      token.append('"', link, '"');
    } else {
      token.textContent = text;
    }
    code.append(token);
    urlValue = isKey && text === '"url"';
  }
  code.append(json.slice(end));
  return code;
}

export async function showExample(id, output, copyCode, status) {
  const results = await runExample(id);
  const fragment = document.createDocumentFragment();
  const note = document.createElement("p");
  note.className = "run-note";
  note.textContent = "Sample data · Run locally with the JavaScript client";
  fragment.append(note);
  for (const { label, value } of results) {
    const head = document.createElement("div");
    head.className = "code-head";
    const name = document.createElement("span");
    name.textContent = label;
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy result";
    copy.setAttribute("aria-label", `Copy ${label} as JSON`);
    head.append(name, copy);
    const pre = document.createElement("pre");
    pre.tabIndex = 0;
    pre.setAttribute("aria-label", `${label} result`);
    const code = jsonCode(value);
    pre.append(code);
    let reset;
    copy.addEventListener("click", async () => {
      const copied = await copyCode(code);
      copy.textContent = copied ? "Copied" : "Use system copy";
      status.textContent = copied ? `Copied ${label} as JSON.` : "Result selected. Use your system copy command.";
      clearTimeout(reset);
      reset = setTimeout(() => { copy.textContent = "Copy result"; }, 2500);
    });
    fragment.append(head, pre);
  }
  output.replaceChildren(fragment);
}
