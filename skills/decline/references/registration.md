# Register Decline

An explicit setup request authorizes registration for the requested client or clients. If Decline is missing during a payment diagnosis, report that and ask before changing settings. Use the current client unless the user asks for another one or several.

## Use the published package

With Node 22.12 or later, use the command for the requested client. Check the current entry with `codex mcp get decline` or `claude mcp get decline` first. Keep a working registration. The first `npx` run may download the package. Requests run locally over stdio. The optional skill installs separately.

### Codex

```sh
codex mcp add decline -- npx -y @pwngh/decline@0.73.0 --mcp
codex mcp get decline
```

### Claude Code

```sh
claude mcp add --transport stdio --scope user decline -- npx -y @pwngh/decline@0.73.0 --mcp
claude mcp get decline
```

### Cursor and Claude Desktop

In Cursor’s MCP settings or Claude Desktop’s advanced configuration, merge the `decline` entry into `mcpServers`. Preserve other servers. Restart the client if needed. If the app cannot find `npx`, set `command` to its absolute path.

```json
{
  "mcpServers": {
    "decline": {
      "command": "npx",
      "args": ["-y", "@pwngh/decline@0.73.0", "--mcp"]
    }
  }
}
```

## Check the connection

Ask “What does Braintree processor response code `2001` mean?” Then add “The same transaction has merchant advice `21`. Inspect both fields and cite both sources.” Expect insufficient funds, contact the customer and stop the affected recurring payment. Check `dataVersion` against the pinned package. The second response should retain both signals.

## Use a local installation

Use the existing Decline checkout or installed npm package. Its root contains `bin/decline.mjs` and `skills/decline`. From that root, find the absolute paths and verify the CLI with Node 22.12 or later.

```sh
decline_root="$(pwd -P)"
decline_node="$(command -v node)"
"$decline_node" "$decline_root/bin/decline.mjs" --help
```

### Codex

Check `codex mcp get decline`. If the entry is missing, register it and check it again.

```sh
codex mcp add decline -- "$decline_node" "$decline_root/bin/decline.mjs" --mcp
codex mcp get decline
```

If Codex has yet to discover `$decline`, link the skill folder in the user skill directory. Check for an existing skill before linking.

```sh
skill_dir="$HOME/.agents/skills"
mkdir -p "$skill_dir"
if [ ! -e "$skill_dir/decline" ] && [ ! -L "$skill_dir/decline" ]; then
    ln -s "$decline_root/skills/decline" "$skill_dir/decline"
fi
```

### Claude Code

Check `claude mcp get decline`. If the entry is missing, register it at user scope and verify that Claude Code reports it connected.

```sh
claude mcp add --transport stdio --scope user decline -- "$decline_node" "$decline_root/bin/decline.mjs" --mcp
claude mcp get decline
```

If Claude Code has yet to discover `/decline`, link the skill folder in its user skill directory. Check for an existing skill before linking.

```sh
skill_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
mkdir -p "$skill_dir"
if [ ! -e "$skill_dir/decline" ] && [ ! -L "$skill_dir/decline" ]; then
    ln -s "$decline_root/skills/decline" "$skill_dir/decline"
fi
```

Keep a working registration. If an existing entry points elsewhere or fails, explain what you found and confirm before replacing it. After registering, check for the native tools. If the active session still lacks them, report that registration succeeded and have the user reopen the client. Continue the diagnosis only when the tools are available.
