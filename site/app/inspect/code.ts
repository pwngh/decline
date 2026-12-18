// The Code tab: the decide() call that reproduces a result, in each client's language. The values come
// from the catalog and the chosen operation. A pasted response is never written into the code.
import type { DecideCall, Language } from "./types.ts";

function escapeHtml(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

function quote(value: string, language: Language) {
  return language === "PHP" ? `'${value.replaceAll("\\", "\\\\").replaceAll("'", "\\'")}'` : JSON.stringify(value);
}

function entries(call: DecideCall) {
  const keys = ["processor", "operation", "api", "field", "code"] as const;
  return keys.flatMap((key) => (call[key] === undefined ? [] : [[key, call[key]!] as const]));
}

/** The call as code, with the response read from a variable named `body`. */
export function callCode(language: Language, call: DecideCall, response: boolean) {
  const pairs = entries(call);
  if (language === "JavaScript") {
    const args = [...pairs.map(([key, value]) => `  ${key}: ${quote(value, language)},`), ...(response ? ["  response: body,"] : [])];
    return `import { decide } from "@pwngh/decline";

const result = decide({
${args.join("\n")}
});

console.log(JSON.stringify(result, null, 2));`;
  }
  if (language === "Python") {
    const args = [...pairs.map(([key, value]) => `    "${key}": ${quote(value, language)},`), ...(response ? ['    "response": body,'] : [])];
    return `import json

from decline import decide

result = decide({
${args.join("\n")}
})

print(json.dumps(result, indent=2))`;
  }
  const args = [...pairs.map(([key, value]) => `    '${key}' => ${quote(value, language)},`), ...(response ? ["    'response' => $body,"] : [])];
  return `<?php

use function Decline\\decide;

require_once __DIR__ . '/vendor/autoload.php';

$result = decide([
${args.join("\n")}
]);

echo json_encode($result, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . "\\n";`;
}

const KEYWORDS: Record<Language | "JSON", RegExp> = {
  JavaScript: /^(?:import|from|const|console|null|true|false)$/,
  Python: /^(?:import|from|print|None|True|False)$/,
  PHP: /^(?:use|function|require_once|echo|__DIR__|JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES)$/,
  JSON: /^(?:true|false|null)$/,
};

const TOKEN = /("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|\$?[A-Za-z_]\w*|-?\d+(?:\.\d+)?|<\?php|[\s\S])/g;

/** Code as HTML with the same token classes the build's highlighter writes, for code made in the browser. */
export function highlightCode(code: string, language: Language | "JSON") {
  let html = "";
  for (const [token] of code.matchAll(TOKEN)) {
    const text = escapeHtml(token);
    if (/^["']/.test(token)) html += `<span class="tok-string">${text}</span>`;
    else if (token === "<?php" || KEYWORDS[language].test(token)) html += `<span class="tok-keyword">${text}</span>`;
    else if (/^-?\d/.test(token) || (language === "JSON" && /^\w/.test(token))) html += `<span class="tok-constant">${text}</span>`;
    else if (/^(?:decide|dumps|json_encode|stringify|log)$/.test(token)) html += `<span class="tok-function">${text}</span>`;
    else html += text;
  }
  return html;
}
