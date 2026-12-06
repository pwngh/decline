import { runExample } from "./examples/run.mjs";

function jsonCode(value) {
  const code = document.createElement("code");
  const json = JSON.stringify(value, null, 2);
  // Keep the serialized quotes, escapes and whitespace in the selected text.
  const citations = /("url": ")((?:[^"\\]|\\.)*)"/gu;
  let end = 0;
  for (const match of json.matchAll(citations)) {
    const url = JSON.parse('"' + match[2] + '"');
    if (!/^https?:\/\//iu.test(url)) continue;
    const start = match.index + match[1].length;
    code.append(json.slice(end, start));
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "json-source";
    link.textContent = match[2];
    code.append(link);
    end = start + match[2].length;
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
