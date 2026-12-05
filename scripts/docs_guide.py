"""Render the two introductory pages using the README and the catalog entry schema."""

import json
import re
from html import escape
from urllib.parse import unquote, urlsplit

from docs_highlight import highlight


def readme_sections(readme):
    """Index our README's named sections, preserving code fences verbatim."""
    sections = {"": []}
    name = ""
    fenced = False
    for line in readme.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.fullmatch(r"#{2,3} (.+)", line)
        if heading:
            name = heading[1]
            sections[name] = []
        elif fenced or not line.startswith("# "):
            sections[name].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def inline(text):
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escape(text))
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def code_example(source, language, label, *, heading=False, source_urls=()):
    tag = "h3" if heading else "span"
    return (
        '<div class="code-block">'
        f'<div class="code-head"><{tag}>{escape(label)}</{tag}></div>'
        f'<pre><code>{highlight(source, language, source_urls=source_urls)}</code></pre></div>'
    )


def fences(section):
    return re.findall(r"^```\w*\n(.*?)\n```$", section, re.MULTILINE | re.DOTALL)


def overview(readme, _catalog):
    parts = readme_sections(readme)
    install = []
    for line in parts["Install"].splitlines():
        if line.startswith("|") and "`" in line:
            _, client, commands, _ = line.split("|")
            source = "\n".join(re.findall(r"`([^`]+)`", commands))
            install.append(code_example(source, "shell", client.strip(), heading=True))

    offline = parts["Install from a local checkout"]
    service = parts["Local HTTP API"]
    setup, request = fences(service)
    offline_commands, = fences(offline)
    return "\n".join([
        f'<p class="lead">{inline(parts[""])}</p>',
        '<section><h2>Install from GitHub</h2>',
        '<div class="example-grid install-grid">', *install, '</div></section>',
        '<section><h2>Install offline</h2>',
        f'<p>{inline(offline.splitlines()[0])}</p>',
        code_example(offline_commands, "shell", "Shell"), '</section>',
        '<section><h2>Run the HTTP API</h2>',
        f'<p>{inline(service.splitlines()[0])}</p>', code_example(setup, "shell", "Shell"),
        '<p>In another terminal, look up a code by its exact field.</p>',
        code_example(request, "shell", "curl"),
        '<p><a href="usage.html">See the lookup parameters, client calls and response fields.</a></p>',
        '</section>',
    ])


def schema_type(prop, definitions):
    if "$ref" in prop:
        return schema_type(definitions[prop["$ref"].rsplit("/", 1)[1]], definitions)
    if "enum" in prop:
        return "string (enum)"
    if "items" in prop:
        return "array of " + schema_type(prop["items"], definitions)
    if "properties" in prop:
        names = ", ".join(prop["properties"])
        return f"object ({names})"
    return prop.get("format", prop["type"])


def entry_table(schema):
    rows = []
    for name, prop in schema["properties"].items():
        kind = schema_type(prop, schema["$defs"])
        required = "Required" if name in schema["required"] else "Optional"
        field = f'<code>{escape(name)}</code>'
        if "description" in prop:
            field += f'<br>{escape(prop["description"])}'
        rows.append(
            f'<tr><th scope="row" data-label="Field">{field}</th>'
            f'<td data-label="Type">{escape(kind)}</td><td data-label="Presence">{required}</td></tr>'
        )
    return (
        '<div class="table-scroll"><table role="table"><thead><tr><th scope="col">Field</th>'
        '<th scope="col">Type</th><th scope="col">Presence</th>'
        '</tr></thead><tbody>' + "\n".join(rows) + '</tbody></table></div>'
    )


def example_result(command, catalog):
    """Resolve the documented four-part curl path against the current catalog."""
    path = urlsplit(command.removeprefix("curl ")).path
    parts = tuple(unquote(part) for part in path.split("/")[2:])
    for entry in catalog["entries"]:
        if tuple(entry[key] for key in ("processor", "api", "field", "code")) == parts:
            return {**entry, "dataVersion": catalog["dataVersion"]}
    raise ValueError(f"README example {path!r} has no exact catalog entry")


def usage(readme, schema, catalog, responses):
    parts = readme_sections(readme)
    service = parts["Local HTTP API"]
    _, command = fences(service)
    entry = example_result(command, catalog)
    path = urlsplit(command.removeprefix("curl ")).path.lstrip("/") + "/index.json"
    published = (f'<p><a href="{escape(path)}">Open this response as JSON</a></p>'
                 if path in responses else "")
    clients = [
        code_example(fences(parts[language])[0], language.lower(), language, heading=True)
        for language in ("JavaScript", "Python", "PHP")
    ]
    return "\n".join([
        '<p class="lead">Look up the code in the field that produced it. '
        'The local HTTP API and offline clients return the same match.</p>',
        '<section><h2>REST request</h2>',
        code_example('GET /v1/{processor}/{api}/{field}/{code}', "http", "HTTP"),
        '<p>Supply the exact processor, response field and code as strings. '
        'Preserve case, spaces and leading zeros. Percent-encode each path segment. '
        'You can omit the API segment when the field identifies one profile for that processor. '
        '<code>GET /v1/processors</code> lists the profiles and their fields.</p>',
        code_example(command, "shell", "curl"), f'<p>{inline(service.splitlines()[-1])}</p>', '</section>',
        '<section><h2>Read the same code offline</h2>',
        '<div class="example-grid">', *clients, '</div></section>',
        '<section><h2>Lookup response</h2>',
        '<p>A match returns the catalog entry plus <code>dataVersion</code>. '
        'A range match echoes the code you supplied. An unknown code returns '
        '<code>reason</code> set to <code>unknown</code>, the original <code>code</code>, '
        'and <code>dataVersion</code>. Invalid lookup parameters return '
        '<code>error</code> set to <code>invalid_input</code>.</p>',
        '<h3 id="lookup-result">Result for the request above</h3>',
        code_example(json.dumps(entry, ensure_ascii=False, indent=2), "json", "JSON",
                     source_urls=[source["url"] for source in entry["sources"]]),
        published, '</section>',
        '<section><h2>Catalog entry schema</h2>',
        '<p>These fields are defined in <code>contracts/entry.schema.json</code>. '
        'Each <code>sources</code> item records a URL, the date it was checked and a short quote.</p>',
        entry_table(schema),
        '<details><summary>Full JSON Schema, including allowed values</summary>',
        code_example(json.dumps(schema, ensure_ascii=False, indent=2), "json", "JSON Schema"),
        '</details></section>',
    ])
