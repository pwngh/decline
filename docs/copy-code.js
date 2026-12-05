// Highlighted spans contain only the original code. Visual wrapping adds no characters.
async function copyCode(code) {
  try {
    await navigator.clipboard.writeText(code.textContent);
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
}
