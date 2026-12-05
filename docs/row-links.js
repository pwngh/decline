// Keep the code itself a normal link, including when clipboard access is unavailable.
(() => {
  document.documentElement.classList.add("row-copy-enabled");
  const notice = document.createElement("div");
  notice.className = "row-copy-notice";
  notice.setAttribute("role", "status");
  document.body.append(notice);
  let timer;

  document.addEventListener("click", async (event) => {
    const button = event.target.closest(".row-copy");
    if (!button) return;

    const link = button.parentElement.querySelector(".row-link");
    const url = new URL(link.href);
    let linkForClipboard = url.href;
    if (url.protocol === "file:") {
      const path = url.pathname.split("/").slice(-2).join("/");
      linkForClipboard = new URL(path + url.hash, "https://pwngh.github.io/decline/").href;
    }
    try {
      await navigator.clipboard.writeText(linkForClipboard);
      notice.textContent = "Row link copied.";
    } catch {
      clearTimeout(timer);
      const field = document.createElement("input");
      field.type = "text";
      field.readOnly = true;
      field.value = linkForClipboard;
      field.setAttribute("aria-label", "Row link to copy");
      notice.textContent = "Use your system copy command. ";
      notice.append(field);
      field.focus();
      field.select();
      field.addEventListener("blur", () => notice.replaceChildren(), { once: true });
      return;
    }
    clearTimeout(timer);
    timer = setTimeout(() => { notice.textContent = ""; }, 3000);
  });
})();
