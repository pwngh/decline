import { createCssVariablesTheme, createHighlighter } from "shiki";

const THEME = "class-names";
const LANGUAGES = ["http", "javascript", "json", "php", "python", "shellscript", "typescript"] as const;
const highlighter = await createHighlighter({
  langs: [...LANGUAGES],
  themes: [createCssVariablesTheme({ name: THEME })],
});

/** The token kinds site.css colors. Everything else stays plain text. */
const COLORED = new Set(["comment", "constant", "function", "keyword", "string", "string-expression"]);

function escapeHtml(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");
}

/**
 * Code as HTML with a class name on each colored token. Shiki writes inline styles by default, which
 * the pages' security policy blocks. `previews` maps a variable to the preview that explains it.
 */
export function highlight(
  code: string,
  lang: (typeof LANGUAGES)[number],
  previews: Record<string, string> = {},
) {
  const { tokens } = highlighter.codeToTokens(code, { lang, theme: THEME });
  return tokens
    .map((line) =>
      line
        .map(({ content, color, offset }) => {
          const kind = /token-([\w-]+)/.exec(color ?? "")?.[1] ?? "";
          let html = escapeHtml(content);
          if (/^"https?:\/\/.*"$/.test(content)) {
            const url = escapeHtml(content.slice(1, -1));
            html = `"<a href="${url}" target="_blank" rel="noopener noreferrer" aria-describedby="external">${url}</a>"`;
          } else if (!/^(string|comment)/.test(kind)) {
            html = html.replace(/(?<![.\w$])\$?[a-zA-Z_]\w*/g, (name, index) => {
              // `failure` in `decline.dwolla.failure()` is a method, even when its dot is in the token before.
              const member = index === 0 && code[offset - 1] === ".";
              return Object.hasOwn(previews, name) && !member
                ? `<button type="button" class="explained" popovertarget="fields-${previews[name]}">${name}</button>`
                : name;
            });
          }
          return COLORED.has(kind) ? `<span class="tok-${kind}">${html}</span>` : html;
        })
        .join(""),
    )
    .join("\n");
}
