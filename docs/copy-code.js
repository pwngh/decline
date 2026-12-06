// Highlighted spans contain only the original code. Visual wrapping adds no characters.
async function copyCode(code) {
  // textContent preserves JSON punctuation across linked, hydrated source URLs.
  const text = code.textContent;
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // A browser can deny clipboard access even after a user clicks Copy.
  }

  const range = document.createRange();
  range.selectNodeContents(code);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
  try {
    if (!document.execCommand("copy")) return false;
  } catch {
    return false;
  }
  selection.removeAllRanges();
  return true;
}

for (const block of document.querySelectorAll(".code-block")) {
  const head = block.querySelector(".code-head");
  const code = block.querySelector("pre code");
  const label = head.textContent;
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", `Copy ${label} code`);

  const status = document.createElement("span");
  status.className = "code-status";
  status.setAttribute("role", "status");
  head.append(button, status);

  let reset;
  button.addEventListener("click", async () => {
    const copied = await copyCode(code);
    button.textContent = copied ? "Copied" : "Use system copy";
    status.textContent = copied ? `${label} copied.` : "Code selected. Use your system copy command.";
    clearTimeout(reset);
    reset = setTimeout(() => {
      button.textContent = "Copy";
      status.textContent = "";
    }, 2500);
  });
  if (block.dataset.run) addRunButton(block, head, status);
}

function addRunButton(block, head, status) {
  const button = document.createElement("button");
  const output = document.createElement("div");
  button.type = "button";
  button.textContent = "Run";
  button.title = "Run this Decline call locally with example data";
  output.className = "example-output";
  output.hidden = true;
  output.id = `run-output-${document.querySelectorAll(".example-output").length + 1}`;
  button.setAttribute("aria-controls", output.id);
  button.setAttribute("aria-expanded", "false");
  head.append(button);
  block.append(output);

  let running = false;
  button.addEventListener("click", async () => {
    if (running) return;
    if (!output.hidden && button.textContent !== "Retry") {
      output.hidden = true;
      button.textContent = "Run";
      button.setAttribute("aria-expanded", "false");
      return;
    }
    running = true;
    button.textContent = "Running…";
    output.setAttribute("aria-busy", "true");
    status.textContent = "Running the example locally.";
    try {
      const { showExample } = await import("./example-output.mjs");
      await showExample(block.dataset.run, output, copyCode, status);
      output.hidden = false;
      button.textContent = "Hide result";
      button.setAttribute("aria-expanded", "true");
      status.textContent = "Example result available below the code.";
    } catch {
      button.textContent = "Retry";
      output.textContent = "The example could not load or run. Choose Retry to try again.";
      output.hidden = false;
      button.setAttribute("aria-expanded", "true");
      status.textContent = output.textContent;
    } finally {
      running = false;
      output.removeAttribute("aria-busy");
    }
  });
}
