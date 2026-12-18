// The commands on the install page. Most are read from the README and the guides, and the ones the docs page also
// shows come from its list, so no command is written twice and no version is typed here.
import coverage from "../../../docs/coverage.md?raw";
import terminal from "../../../docs/javascript.md?raw";
import attestation from "../../../docs/release-attestation.md?raw";
import readme from "../../../README.md?raw";
import registration from "../../../skills/decline/references/registration.md?raw";
import { dataVersion } from "../catalog.server.ts";
import type { CodeBlock } from "../components/code.tsx";
import { RESULTS } from "../docs/results.server.ts";
import { CODE as DOCS, STATUS_CODES } from "../docs/samples.server.ts";
import { highlight } from "../highlight.server.ts";
import { codeIn, codeUnder, installCommand, mcpLaunch, onlyCode, publishedVersion } from "../markdown.server.ts";

/** A shell command, with one line under it that says what it does. `Backticks` mark code. */
function shell(label: string, code: string, line?: string): CodeBlock {
  return { label, html: highlight(code, "shellscript"), ...(line ? { line } : {}) };
}

/** The README's command for projects that import "decline". */
function aliasCommand() {
  const command = /`(npm install decline@npm:[^`]+)`/.exec(readme)?.[1];
  if (!command) throw new Error("The README no longer gives the decline alias.");
  return command;
}

/** The first version with `decide` on the command line, in MCP and in POST /v1/decide, as the guide states it. */
function decideSince() {
  const version = /`decide` needs (\S+) or later/.exec(terminal)?.[1];
  if (!version) throw new Error("docs/javascript.md no longer says which version added decide.");
  return version;
}

const LOCAL = "Use a local installation";

const CODE = {
  javascript: shell("JavaScript", installCommand("JavaScript")),
  python: shell("Python", installCommand("Python")),
  php: shell("PHP", installCommand("PHP")),
  alias: shell("JavaScript · alias", aliasCommand()),
  checkout: shell("From a checkout", codeIn(readme, "Install from a local checkout")),
  verify: shell("Verify a download", onlyCode(attestation, "docs/release-attestation.md")),
  build: shell("Build the archives", codeIn(coverage, "Build a tested package bundle")),
  cli: shell("Command line", codeIn(readme, "Command line")),
  mcpServer: shell("MCP server", mcpLaunch()),
  codex: DOCS.codex,
  claudeCode: DOCS.claudeCode,
  mcpConfig: DOCS.mcpConfig,
  localPaths: shell("Local installation", codeIn(registration, LOCAL)),
  codexLocal: shell("Codex · local installation", codeUnder(registration, LOCAL, "Codex")),
  claudeCodeLocal: shell("Claude Code · local installation", codeUnder(registration, LOCAL, "Claude Code")),
  codexSkill: shell("Codex · skill", codeUnder(registration, LOCAL, "Codex", 1)),
  claudeCodeSkill: shell("Claude Code · skill", codeUnder(registration, LOCAL, "Claude Code", 1)),
  startServer: DOCS.startServer,
  holdLookup: DOCS.holdLookup,
  docker: shell("Shell", `docker build -t decline-api .
docker run --rm -p 127.0.0.1:3000:3000 decline-api`),
  pins: shell("Shell", `pin_dir="$HOME/.local/share/decline-http"
mkdir -p "$pin_dir"
docker build -t decline-api .
image_id=$(docker image inspect --format '{{.Id}}' decline-api)
python3 scripts/http_pins.py add "$pin_dir/pins" "$image_id"
python3 scripts/http_pins.py compose "$pin_dir/pins" "$image_id" > "$pin_dir/compose.new" &&
  mv "$pin_dir/compose.new" "$pin_dir/compose.json" &&
  docker compose -p decline-http -f "$pin_dir/compose.json" up -d --remove-orphans`,
    "Registers the image for its catalog version and starts the pinned gateway, from a source checkout with Python 3.9+ and Docker Compose v2 or later.",
  ),
  pinnedLookup: shell(
    "Pinned lookup",
    `curl http://127.0.0.1:3000/v1@${dataVersion}/authorize.net/json/transactionResponse.responseCode/4`,
    "Looks up status `4` through the registered version’s URL.",
  ),
};

export const INSTALL = {
  code: CODE,
  results: { holdLookup: RESULTS.holdLookup },
  statusCodes: STATUS_CODES,
  /** The version the published packages bundle, which the README's commands pin. */
  published: publishedVersion(),
  dataVersion,
  decideSince: decideSince(),
};
