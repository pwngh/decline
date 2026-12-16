function phpString(value) {
  return "'" + value.replaceAll("\\", "\\\\").replaceAll("'", "\\'") + "'";
}

function literal(value, lang, depth = 0) {
  const php = lang === "PHP";
  const js = lang === "JavaScript";
  if (typeof value === "string" && php) return phpString(value);
  if (value === null || typeof value !== "object") {
    if (lang === "Python") {
      if (value === null) return "None";
      if (typeof value === "boolean") return value ? "True" : "False";
    }
    return JSON.stringify(value);
  }
  const list = Array.isArray(value);
  const [open, close] = php || list ? ["[", "]"] : ["{", "}"];
  const step = js ? "  " : "    ";
  const indent = step.repeat(depth);
  const entries = Object.entries(value).map(([key, child]) => {
    let prefix = "";
    if (!list) {
      if (php) prefix = phpString(key) + " => ";
      else if (js && /^[a-zA-Z_$][\w$]*$/.test(key)) prefix = key + ": ";
      else prefix = JSON.stringify(key) + ": ";
    }
    return indent + step + prefix + literal(child, lang, depth + 1) + ",";
  });
  if (!entries.length) return open + close;
  return [open, ...entries, indent + close].join("\n");
}

export function snippetsFor(args, checkout = false) {
  const method = args.response ? "inspect" : "lookup";
  const cli = checkout ? "node bin/decline.mjs" : "npx -y @pwngh/decline@0.73.0";
  const command = args.response
    ? `inspect --processor ${args.processor} --operation ${args.operation}`
    : "lookup";
  const url = "http://127.0.0.1:3000/v1/";
  const shell = (s) => "'" + s.replaceAll("'", "'\\''") + "'";
  const json = JSON.stringify(args, null, 2).replaceAll("\n", "\n  ");
  const path = [args.processor, args.api, args.field, args.code].map(encodeURIComponent).join("/");
  const request = {
    jsonrpc: "2.0",
    id: 1,
    method: "tools/call",
    params: {
      name: method,
      arguments: args,
      _meta: {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
      },
    },
  };

  return {
    CLI: `${cli} ${command} <<'JSON'
${JSON.stringify(args.response ?? args, null, 2)}
JSON`,

    JavaScript: `import { ${method} } from "@pwngh/decline";

const report = ${method}(${literal(args, "JavaScript")});

console.log(JSON.stringify(report, null, 2));`,

    Python: `import json

from decline import ${method}

report = ${method}(
    ${literal(args, "Python", 1)}
)

print(json.dumps(report, indent=2))`,

    PHP: `<?php

require __DIR__ . '/vendor/autoload.php';

$report = \\Decline\\${method}(${literal(args, "PHP")});

$flags = JSON_PRETTY_PRINT
    | JSON_UNESCAPED_SLASHES
    | JSON_THROW_ON_ERROR;

echo json_encode($report, $flags) . "\\n";`,

    curl: args.response
      ? `curl -sS ${url}inspect \\
  --json ${shell(json)}`
      : `curl -sS ${shell(url + path)}`,

    MCP: JSON.stringify(request),
  };
}

// Never copy submitted object keys, IDs, URLs or unknown values. Rebuild a small
// example exclusively from known catalog fields, then require identical signals.
export function replay(inspect, report) {
  const { processor, operation, signals } = report;
  if (!report.primary || !signals.length || signals.some((s) => !s.result.baseAction)) return;
  const response = Object.create(null);
  for (const s of signals) {
    if (s.index !== undefined || !/^\w+(?:\.\w+)*$/.test(s.field)) return;
    const path = s.field.split(".");
    let obj = response;
    while (path.length > 1) {
      const key = path.shift();
      if (key in Object.prototype) return;
      obj = obj[key] ??= Object.create(null);
      if (typeof obj !== "object") return;
    }
    if (path[0] in Object.prototype || Object.hasOwn(obj, path[0])) return;
    obj[path[0]] = s.result.code;
  }
  // This field is required to qualify payment advice and is not itself a catalog code.
  if (processor === "checkout.com" && response.processing) response.approved = false;
  const args = { processor, operation, response },
    again = inspect(args);
  if (
    JSON.stringify(again.signals) === JSON.stringify(signals) &&
    JSON.stringify(again.primary) === JSON.stringify(report.primary)
  )
    return args;
}
