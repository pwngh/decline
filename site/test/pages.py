"""Check the built pages: their security policy, their links, and nothing lost from the published ones."""

from base64 import b64encode
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from struct import unpack_from
import subprocess
import sys
import unittest
from urllib.parse import quote, unquote, unquote_plus, urljoin, urlsplit
from xml.etree import ElementTree

SITE = Path(__file__).resolve().parents[1]
ROOT = SITE.parent
BUILD = SITE / "build/client"
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT / "clients/python"))
import decline  # noqa: E402  The library's Python client reads the same catalog.
ORIGIN = "https://pwngh.github.io"
BASE = ORIGIN + "/decline/"

POLICY = {
    "default-src": ["'self'"], "connect-src": ["'self'"], "img-src": ["'self'", "data:"],
    "object-src": ["'none'"], "base-uri": ["'none'"], "form-action": ["'none'"],
}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
INLINE = {"a", "abbr", "code", "em", "kbd", "span", "strong", "wbr"}
# Pages that later changes add. A link to one of these is right but has no target yet.
PLANNED = set()
# Pages the new site adds to the published ones.
ADDED_PAGES = ["install/"]
# Sections that left a published page for another page. The old address sends each one's fragment there.
MOVED_SECTIONS = {"usage.html": {"container": "install/", "http-pins": "install/"}}
# The site's address as text, in a file of any kind.
ADDRESS = re.compile(r"https://pwngh\.github\.io/decline/[^\s)\]\"'<>`\\]*")
# Wording that differs from the published pages on purpose.
REWORDED = {
    "Run uses example data in this tab.": "Open Example result to see what the library returns for sample data.",
    "The published 0.73.0 pin does not include decide or the 0.74.0 advice fields.":
        "Servers before 0.74.0 have no decide tool and cannot read the 0.74.0 advice fields.",
    "for the separate merchant advice 03 says": "for the separate merchant advice. Advice 03 says",
    # The menu's links sit side by side in the HTML, so their text runs together.
    "Overview & Installation": "OverviewInstall",
}
# Sentences the new pages add. The old homepage showed the first with results from these fields. The second
# leads from the docs page to the sections that moved.
ADDED = ["This advice requires decline 0.74.0 or later. Check the installed dataVersion.",
         "To run it in Docker or keep a versioned API URL, see Install."]
# Links the new pages add: the menu's Install link on every page, the second sentence's link on the docs page, and
# on the API Reference the link to each function's returned fields.
MENU_LINKS = [BASE + "install/"]
FUNCTIONS = {"lookup": "lookup", "inspect": "inspect", "inspectBatch": "inspect-batch",
             "detectAndInspect": "detect-and-inspect", "decide": "decide", "processors": "processors"}
ADDED_LINKS = {"docs/": [BASE + "install/#container"],
               "reference/": [f"{BASE}reference/#{anchor}-returns" for anchor in FUNCTIONS.values()]}
# Gzipped size limits, in bytes, for the homepage's first load and for what it loads later, by chunk name.
FIRST_LOAD = {"index.html": 16_000, "preloaded": 154_000, "inspector.js": 15_000, "inspector.css": 3_500,
              "operations.js": 3_000, "home.js": 3_000, "home.css": 2_600}
LATER = {"run.js": 14_000, "marks.js": 6_000, "tree.js": 3_000, "search-dialog.js": 6_000}
# Text a new page changes on purpose, as (old, new, count). Each old text occurs exactly count times. Each error's
# fields now show the library's JSON, in the error table and again in that error's preview.
TRIGGERS = {
    "invalid_input": "Malformed or unsupported input, invalid lookup scope or code grammar, or malformed batch or item.",
    "multiple_matches": "A provider helper found several populated positions for the selected field and no index "
                        "was supplied.",
    "operation_required": "The processor has several inspection operations and the request omitted the operation.",
    "ambiguous_operation": "Several structural operation signatures match the parsed response.",
    "unrecognized_operation": "The input is not a parsed response object, or no structural operation signature "
                              "matches it.",
    "decision_unavailable": "The entry or context requires rule evaluation outside the supported offline decision "
                            "path.",
    "catalog_integrity_failed": "A supplied pin is malformed, fails to match, or the pinned catalog cannot be read "
                                "or decoded.",
}
ERROR_FIELDS = {
    "invalid_input": ("{error}. Decisions may add issue. Detection adds detectedOperation when exactly one operation "
                      "matched.",
                      '{"error": "invalid_input"}. Decisions may add issue, as in {"error": "invalid_input", '
                      '"issue": "field_required"}. Detection adds detectedOperation when exactly one operation '
                      'matched.'),
    "multiple_matches": ("{error, field, count}. Adds indices: number[] if positions differ from the contiguous "
                         "sequence starting at zero.",
                         '{"error": "multiple_matches", "field": "errors[].code", "count": 2} for two Square error '
                         'codes. When the positions aren’t 0, 1, 2 and so on, it adds indices, as in '
                         '{"error": "multiple_matches", "field": "errors[].code", "count": 2, "indices": [0, 2]}.'),
    "operation_required": ("{error, operations: string[]} with the available short operation names.",
                           'Lists the available short operation names, as in {"error": "operation_required", '
                           '"operations": ["transaction", "getTransactionDetails", "acceptJs"]} for Authorize.net.'),
    "ambiguous_operation": ("{error, candidates: string[]} with sorted qualified helper names.",
                            'Lists the sorted qualified helper names, as in {"error": "ambiguous_operation", '
                            '"candidates": ["authorizeNet.transaction", "stripe.error"]}.'),
    "unrecognized_operation": ("{error}.", '{"error": "unrecognized_operation"}.'),
    "decision_unavailable": ("{error}. Response decisions can return this object under primaryDecision.",
                             '{"error": "decision_unavailable"}. Response decisions can return this object under '
                             'primaryDecision.'),
    "catalog_integrity_failed": ("{error}.", '{"error": "catalog_integrity_failed"}.'),
}
CHANGED_TEXT = {"reference/": [(f"{TRIGGERS[name]} {old}", f"{TRIGGERS[name]} {new}", 2)
                               for name, (old, new) in ERROR_FIELDS.items()]}
# Parts of a published page a new page replaces, from the first text up to the second, with the text that takes
# their place. The old returned fields table now sits under each call, which test_returned_fields_split_keeps_every_row
# checks row by row.
REPLACED = {"reference/": [("Output Fields, Enums & Error Shapes Returned fields ", " Enum values Select a value",
                            "Output Fields, Enums & Error Shapes Returned fields Each call lists its returned fields "
                            "and examples under it: lookup, inspect, inspectBatch, detectAndInspect, decide and "
                            "processors.")]}
# Lines llms.txt adds to the published one.
ADDED_LINES = ["- [Install](https://pwngh.github.io/decline/install/): Package managers, offline installs, the "
               "command line, MCP and the self-hosted HTTP API."]


class Page(HTMLParser):
    """What readers, links and browsers depend on in one page."""

    def __init__(self, html, address):
        super().__init__()
        self.address = address
        self.head, self.ids = {}, []
        self.inline_scripts, self.policies = [], []
        self.unsafe, self.loaded_early = [], []
        self.links = {"nav": [], "main": [], None: []}
        self.explained, self.code = [], []
        self.preload_priorities = set()
        self.headings = []
        # Where a page at an old address sends visitors, with scripts and without, and where moved sections went.
        self.forward = self.refresh = None
        self.anchors = {}
        self._text = {"nav": [], "main": [], None: []}
        self._open = []
        self.feed(html)

    def text(self, region):
        return " ".join("".join(self._text[region]).split())

    def _region(self):
        if any(silent for _, _, silent in self._open):
            return None
        return next((region for _, region, _ in reversed(self._open) if region), None)

    def _add_text(self, text):
        self._text[self._region()].append(text)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag not in VOID:
            region = tag if tag == "main" or attrs.get("id") == "sections" else None
            # The published pages add Copy buttons and example results with scripts, or hide a control
            # until its script runs. None of that is in their HTML. The new pages add each function's
            # returned fields and examples, a label for each tab of a set, and the HTTP methods beside the
            # functions in the menu.
            silent = (tag in ("script", "style", "title") or (tag == "button" and "hidden" in attrs)
                      or attrs.get("class") in ("copy", "result", "returns", "method") or "data-tab" in attrs)
            self._open.append((tag, region, silent))
        if tag not in INLINE:
            self._add_text(" ")
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append("")
        if tag == "pre" and not any(silent for _, _, silent in self._open):
            self.code.append("")
        # A name with a preview, such as a variable in a code sample.
        if preview := attrs.get("data-fields") or attrs.get("data-field-preview"):
            self.explained.append("fields-" + preview)
        if "explained" in attrs.get("class", "").split():
            self.explained.append(attrs["popovertarget"])
        if tag == "a" and "href" in attrs:
            self.links[self._region()].append(urljoin(self.address, attrs["href"]))
        if tag == "script" and "src" not in attrs:
            self.inline_scripts.append("")
        if tag == "script" and "data-to" in attrs:
            self.forward = urljoin(self.address, attrs["data-to"])
            self.anchors = {anchor: urljoin(self.address, page)
                            for anchor, page in json.loads(attrs.get("data-anchors", "{}")).items()}
        if tag == "meta" and attrs.get("http-equiv") == "refresh":
            self.refresh = attrs["content"]
        if tag in ("script", "link", "style") and not self.policies:
            self.loaded_early.append(tag)
        if tag == "style" or any(name == "style" or name.startswith("on") for name in attrs):
            self.unsafe.append(self.get_starttag_text())
        if tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy":
            self.policies.append(attrs["content"])
        if tag == "meta" and (name := attrs.get("name") or attrs.get("property")):
            self.head[name] = attrs["content"]
        if tag == "link" and attrs["rel"] == "modulepreload":
            self.preload_priorities.add(attrs.get("fetchpriority"))
        if tag == "link" and attrs["rel"] == "canonical":
            self.head["canonical"] = attrs["href"]

    def handle_endtag(self, tag):
        if tag not in INLINE:
            self._add_text(" ")
        if tag not in VOID:
            assert self._open.pop()[0] == tag, f"{self.address} closes {tag} out of order"

    def handle_data(self, data):
        self._add_text(data)
        if any(tag == "pre" for tag, _, _ in self._open) and not any(silent for _, _, silent in self._open):
            self.code[-1] += data
        if any(re.fullmatch(r"h[1-6]", tag) for tag, _, _ in self._open):
            self.headings[-1] += data
        tag = self._open[-1][0] if self._open else None
        if tag == "title":
            self.head["title"] = data
        if tag == "script" and data:
            self.inline_scripts[-1] += data


class JsonViews(HTMLParser):
    """Each result a page shows: its label, the JSON in its lines and folds, and the line numbers a fold skips."""

    def __init__(self, html):
        super().__init__()
        self.views, self._open, self._view, self._part = [], [], None, None
        self.feed(html)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        classes = attrs.get("class", "").split()
        if tag not in VOID:
            self._open.append("fold" if tag == "details" and "json-fold" in classes else tag)
        if "json-view" in classes:
            self._view = {"example": attrs.get("data-example"), "label": None, "lines": [], "folds": [],
                          "depth": len(self._open)}
            self.views.append(self._view)
        elif self._view is None:
            return
        if tag == "details" and "json-fold" in classes:
            self._view["folds"].append({"path": attrs["data-path"], "lines": int(attrs["data-lines"]),
                                        "same": attrs.get("data-same"), "line": None, "hidden": 0, "skips": 0})
        if tag == "span" and self._view["label"] is None and self._open[-2:-1] == ["div"]:
            self._part = "label"
        if tag == "code" and self._open[-2:-1] in (["pre"], ["summary"]):
            self._part = self._open[-2]
            self._view["lines"].append("")
        if tag == "i" and (skip := re.fullmatch(r"skip-(\d+)", attrs.get("class", ""))):
            self._view["folds"][-1]["skips"] += int(skip[1])

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        self._open.pop()
        if self._view is None:
            return
        if tag == "code" and self._part in ("pre", "summary"):
            lines = self._view["lines"].pop().split("\n")
            if self._part == "summary":
                self._view["folds"][-1]["line"] = len(self._view["lines"]) + 1
            elif "fold" in self._open:
                self._view["folds"][-1]["hidden"] = len(lines)
            self._view["lines"].extend(lines)
            self._part = None
        if tag == "span" and self._part == "label":
            self._part = None
        if len(self._open) < self._view["depth"]:
            self._view = None

    def handle_data(self, data):
        if self._view is None:
            return
        if self._part == "label":
            self._view["label"] = (self._view["label"] or "") + data
        elif self._part in ("pre", "summary"):
            self._view["lines"][-1] += data


class Tables(HTMLParser):
    """Each labelled table's rows, as the text of their cells and the code in them, and the code in each paragraph
    of a given class."""

    def __init__(self, html, paragraph=None):
        super().__init__()
        self.tables, self.paragraphs = {}, []
        self._paragraph, self._rows, self._cell, self._depth = paragraph, None, None, []
        self.feed(html)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "div" and attrs.get("role") == "region" and "aria-label" in attrs:
            self._rows = self.tables.setdefault(attrs["aria-label"], [])
        if self._rows is not None and tag == "tr":
            self._rows.append([])
        if self._rows is not None and tag in ("th", "td") and self._rows and attrs.get("scope") != "col":
            self._cell = {"text": "", "code": []}
            self._rows[-1].append(self._cell)
        if tag == "p" and self._paragraph and attrs.get("class") == self._paragraph:
            self._cell = {"text": "", "code": []}
            self.paragraphs.append(self._cell)
        if tag == "code" and self._cell is not None:
            self._cell["code"].append("")
        if tag not in VOID:
            self._depth.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self._depth:
            self._depth.pop()
        if tag in ("th", "td", "p"):
            self._cell = None
        if tag == "table":
            self.tables[next(label for label, rows in self.tables.items() if rows is self._rows)] = [
                row for row in self._rows if row]
            self._rows = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"] += data
            if self._depth and "code" in self._depth[-2:] and self._cell["code"]:
                self._cell["code"][-1] += data


class Sets(HTMLParser):
    """Each set of language tabs: its radios, its labels, and the code labels in each panel."""

    def __init__(self, html):
        super().__init__()
        self.sets, self.example_grids = [], 0
        self._open, self._set, self._label, self._panel, self._head = [], None, None, None, None
        self.feed(html)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        classes = attrs.get("class", "").split()
        if tag not in VOID:
            self._open.append(tag)
        if "example-grid" in classes:
            self.example_grids += 1
        if "language-tabs" in classes:
            self._set = {"depth": len(self._open), "radios": [], "labels": [], "panels": {}}
            self.sets.append(self._set)
        if self._set is None:
            return
        depth = len(self._open) - self._set["depth"]
        if tag == "input" and depth == 0:
            self._set["radios"].append(attrs)
        if tag == "label" and depth == 1:
            self._label = ""
        if "radio-panel" in classes and depth == 1:
            self._panel = self._set["panels"].setdefault(attrs["id"], {"labels": [], "numbered": []})
        if self._panel is not None and "code-block" in classes:
            self._head = "numbered" if "numbered" in classes else "labels"
        if self._panel is not None and tag == "span" and self._head and self._open[-2:-1] == ["div"]:
            self._panel["labels"].append("")
            if self._head == "numbered":
                self._panel["numbered"].append(len(self._panel["labels"]) - 1)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        self._open.pop()
        if self._set is None:
            return
        if tag == "label" and self._label is not None:
            self._set["labels"].append(self._label)
            self._label = None
        if tag == "span" and self._head:
            self._head = None
        if self._panel is not None and tag == "div" and len(self._open) == self._set["depth"]:
            self._panel = None
        if len(self._open) < self._set["depth"]:
            self._set = None

    def handle_data(self, data):
        if self._label is not None:
            self._label += data
        if self._panel is not None and self._head and self._panel["labels"]:
            self._panel["labels"][-1] += data


def cut(html, ids):
    """A page without the sections that have these ids, and the sections cut out, by id."""
    sections = {}

    def take(match):
        sections[match[1]] = match[0]
        return ""

    if not ids:
        return html, sections
    pattern = r'<section id="(%s)">.*?</section>' % "|".join(map(re.escape, ids))
    return re.sub(pattern, take, html, flags=re.S), sections


def code_blocks(markdown, heading):
    """The code blocks under one heading of a Markdown file, up to the next heading of level 2 or 3."""
    part = next(part for part in re.split(r"^#{2,3} ", markdown, flags=re.M) if part.startswith(heading + "\n"))
    return re.findall(r"^```\w*\n(.*?)\n```$", part, re.M | re.S)


def moved(address, here=None):
    """The new address for an old one, including an old address quoted inside another link.

    A search link on page `here` used to open the homepage. Search now opens on the page itself.
    """
    address = re.sub(r"(/decline/)index\.html", r"\1", unquote_plus(address))
    address = re.sub(r"(/decline/)usage\.html", r"\1docs/", address)
    address = re.sub(r"(/decline/(?:reference|(?:providers|categories)/[\w-]+))\.html", r"\1/", address)
    if here and address.startswith(BASE + "?q="):
        address = here + address.removeprefix(BASE)
    return address


EXAMPLES_FILE = SITE / "app/returns/examples.json"
EXAMPLES = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
# The JavaScript client's own text for each example, printed as the build prints it.
NODE_EXAMPLES = r"""
import * as client from "@pwngh/decline";
import { readFileSync } from "node:fs";
const { returns } = JSON.parse(readFileSync(process.argv[1], "utf8"));
const printed = {};
for (const entry of Object.values(returns).flat()) {
  let result = entry.call === "processors" ? client.processors() : client[entry.call](entry.input);
  if (entry.select) result = result.find((item) => Object.entries(entry.select).every(([key, value]) => item[key] === value));
  printed[entry.id] = JSON.stringify(result, null, 2);
}
process.stdout.write(JSON.stringify(printed));
"""
PYTHON_CALLS = {"decide": "decide", "lookup": "lookup", "inspect": "inspect", "inspectBatch": "inspect_many",
                "detectAndInspect": "detect_and_inspect", "processors": "processors"}


def python_result(entry):
    """What the Python client returns for an examples.json call."""
    function = getattr(decline, PYTHON_CALLS[entry["call"]])
    result = function() if entry["call"] == "processors" else function(entry["input"])
    if isinstance(entry.get("select"), dict):
        result, = [item for item in result if all(item.get(key) == value for key, value in entry["select"].items())]
    return result


def transported(result):
    """A result as HTTP, the CLI and MCP send it: an unmapped code's value is left out, as transport-result.mjs does."""
    if isinstance(result, list):
        return [transported(item) for item in result]
    if result.get("reason") == "unknown" and "sources" not in result:
        return {"reason": "unknown", "dataVersion": result["dataVersion"]}
    if "report" in result:
        return {**result, "report": transported(result["report"])}
    if "signals" not in result:
        return result
    return {**result, "signals": [{**signal, "result": transported(signal["result"])} for signal in result["signals"]]}


def python_shape(entry):
    """What the Python client returns for an examples.json shape."""
    if "schema" in entry:
        # The only value the schema allows: its required keys, each with its constant.
        file, _, pointer = entry["schema"].partition("#")
        schema = json.loads((ROOT / file).read_text(encoding="utf-8"))
        for key in pointer.strip("/").split("/"):
            schema = schema[key]
        return {key: schema["properties"][key]["const"] for key in schema["required"]}
    data = entry["input"] * entry["repeat"] if "repeat" in entry else entry["input"]
    pins = {"expected_catalog_sha256": entry["options"]["expectedCatalogSha256"]} if "options" in entry else {}
    if entry["call"].startswith("decline."):
        _, provider, operation = entry["call"].split(".")
        result = getattr(getattr(decline.decline, provider), operation)(data)
    else:
        result = getattr(decline, PYTHON_CALLS[entry["call"]])(data, **pins)
    for key in entry.get("select", "").split(".") if isinstance(entry.get("select"), str) else []:
        result = result[int(key)] if isinstance(result, list) else result[key]
    return transported(result) if entry.get("transport") else result


def spans(value):
    """Each path's first and last line in the value printed with two-space indents, as fold.ts lays it out."""
    found, line = {}, 0

    def walk(node, path):
        nonlocal line
        line += 1
        first = line
        items = list(enumerate(node)) if isinstance(node, list) else list(node.items()) if isinstance(node, dict) else []
        for key, item in items:
            walk(item, f"{path}.{key}" if path else str(key))
        if items:
            line += 1
        found.setdefault(path, (first, line))

    walk(value, "")
    return found



class BuiltPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {}
        for file in sorted(BUILD.rglob("*.html")):
            path = file.relative_to(BUILD).as_posix()
            cls.pages[path] = Page(file.read_text(encoding="utf-8"), BASE + path.removesuffix("index.html"))
        # The pages at the old site's addresses send visitors on. Like 404.html, they load no modules.
        cls.forwarding = {path for path, page in cls.pages.items() if page.forward}
        cls.static = cls.forwarding | {"404.html"}

    def reach(self, address):
        """The file an address of the site serves, after any page at an old address sends the visitor on."""
        url = urlsplit(address)
        path = url.path.removeprefix("/decline/")
        if path in self.forwarding:
            page = self.pages[path]
            path = page.anchors.get(url.fragment, page.forward).removeprefix(BASE)
        return path + "index.html" if path == "" or path.endswith("/") else path

    def test_every_page_carries_the_security_policy(self):
        self.assertIn("404.html", self.pages)
        self.assertTrue(self.forwarding)
        for path, page in self.pages.items():
            with self.subTest(path=path):
                self.assertEqual(page.loaded_early, [])
                self.assertEqual(page.unsafe, [])
                self.assertEqual(page.head["referrer"], "no-referrer")
                policy, = page.policies
                rules = {name: values for name, *values in (rule.split() for rule in policy.split(";"))}
                hashes = [f"'sha256-{b64encode(sha256(code.encode()).digest()).decode()}'"
                          for code in page.inline_scripts]
                self.assertEqual(rules.pop("script-src"), ["'self'", *hashes])
                self.assertEqual(rules, POLICY)

    def test_headings_end_without_a_period(self):
        for path, page in self.pages.items():
            self.assertFalse([heading for heading in page.headings if heading.strip().endswith(".")], path)

    def test_scripts_wait_for_text_and_styles(self):
        for path, page in self.pages.items():
            self.assertEqual(page.preload_priorities, set() if path in self.static else {"low"}, path)

    def test_every_link_reaches_a_page_and_anchor(self):
        anchors = {page.address: set(page.ids) for page in self.pages.values()}
        for path, page in self.pages.items():
            self.assertEqual(len(page.ids), len(set(page.ids)), f"{path} repeats an id")
            self.assertEqual(set(page.explained) - set(page.ids), set(), f"{path} lacks a preview")
            for link in {link for links in page.links.values() for link in links}:
                url = urlsplit(link)
                self.assertEqual(url.scheme, "https", f"{path} links to {link}")
                if not link.startswith(ORIGIN):
                    continue
                self.assertTrue(link.startswith(BASE), f"{path} links outside the site: {link}")
                target = link.partition("#")[0].partition("?")[0]
                if target in anchors:
                    if url.fragment:
                        self.assertIn(unquote(url.fragment), anchors[target], f"{path} links to {link}")
                elif target.removeprefix(BASE) not in PLANNED:
                    self.assertTrue((BUILD / target.removeprefix(BASE)).is_file(), f"{path} links to {link}")

    def test_published_pages_keep_their_text_anchors_and_links(self):
        published = [DOCS / "usage.html", DOCS / "reference.html",
                     *DOCS.glob("providers/*.html"), *DOCS.glob("categories/*.html")]
        for file in sorted(published):
            path = file.relative_to(DOCS).as_posix()
            sections = MOVED_SECTIONS.get(path, {})
            html, cut_out = cut(file.read_text(encoding="utf-8"), sections)
            old = Page(html, BASE + path)
            with self.subTest(path=path):
                self.assertEqual(set(cut_out), set(sections))
                page = moved(old.address).removeprefix(BASE)
                new = self.pages[page + "index.html"]
                self.assertEqual(new.address, moved(old.address))
                self.assertEqual(new.head, {name: moved(value) for name, value in old.head.items()})
                # One empty panel used to show every preview. Nothing links to it.
                self.assertEqual(set(old.ids) - set(new.ids) - {"result-fields"}, set())
                self.assertEqual(new.explained, old.explained)
                self.assertEqual(new.code, old.code)
                for region, links in (("nav", MENU_LINKS), ("main", ADDED_LINKS.get(page, []))):
                    text = old.text(region)
                    for before, after in REWORDED.items():
                        text = text.replace(before, after)
                    for before, after, count in CHANGED_TEXT.get(page, []) if region == "main" else []:
                        self.assertEqual(text.count(before), count, before)
                        text = text.replace(before, after)
                    for start, end, after in REPLACED.get(page, []) if region == "main" else []:
                        self.assertEqual((text.count(start), text.count(end)), (1, 1), start)
                        text = text[:text.index(start)] + after + text[text.index(end):]
                    added = new.text(region)
                    for sentence in ADDED:
                        added = added.replace(sentence + " ", "")
                    self.assertEqual(added, text)
                    found = [unquote_plus(link) for link in new.links[region]]
                    for link in links:
                        self.assertEqual(found.count(link), 1, f"{page} should add one link to {link}")
                        found.remove(link)
                    self.assertEqual(found, [moved(link, new.address) for link in old.links[region]])
            # A moved section keeps its id, its code and every sentence on its new page.
            for anchor, target in sections.items():
                with self.subTest(path=path, section=anchor):
                    _, arrived = cut((BUILD / target / "index.html").read_text(encoding="utf-8"), [anchor])
                    before = Page(f"<main>{cut_out[anchor]}</main>", old.address)
                    after = Page(f"<main>{arrived[anchor]}</main>", BASE + target)
                    self.assertEqual(after.ids, before.ids)
                    self.assertEqual(after.code, before.code)
                    self.assertEqual(after.explained, before.explained)
                    self.assertEqual(after.text("main"), before.text("main"))
                    self.assertEqual([unquote_plus(link) for link in after.links["main"]],
                                     [moved(link, after.address) for link in before.links["main"]])

    def test_generated_output_is_the_library_s(self):
        """Every result block is the library's JSON as printed, folded only where the rules allow."""
        printed = json.loads(subprocess.run(["node", "--input-type=module", "-e", NODE_EXAMPLES, str(EXAMPLES_FILE)],
                                            cwd=ROOT, check=True, capture_output=True, text=True).stdout)
        entries = {entry["id"]: entry for entries in EXAMPLES["returns"].values() for entry in entries}
        shown = set()
        for path in ("docs/index.html", "reference/index.html", "install/index.html"):
            for view in JsonViews((BUILD / path).read_text(encoding="utf-8")).views:
                text = "\n".join(view["lines"])
                where = (path, view["label"], view["example"])
                value = json.loads(text)
                self.assertEqual(text, json.dumps(value, indent=2, ensure_ascii=False), where)
                places = spans(value)
                hidden = [(fold["line"] + 1, fold["line"] + fold["lines"]) for fold in view["folds"]]
                for fold, (first, last) in zip(view["folds"], hidden):
                    # A closed fold skips the numbers of the lines it hides.
                    self.assertEqual((fold["hidden"], fold["skips"]), (fold["lines"], fold["lines"]), where)
                    self.assertEqual(places[fold["path"]], (fold["line"], last), where)
                    if fold["same"]:
                        twin = places[fold["same"]]
                        self.assertLess(twin[1], fold["line"], where)
                        self.assertFalse([1 for start, end in hidden if start <= twin[1] and twin[0] <= end], where)
                        self.assertEqual(self.value_at(value, fold["same"]), self.value_at(value, fold["path"]), where)
                self.assertEqual(hidden, sorted(hidden), where)
                self.assertFalse([1 for (_, end), (start, _) in zip(hidden, hidden[1:]) if start <= end + 1], where)
                if not view["example"]:
                    continue
                entry = entries[view["example"]]
                shown.add(entry["id"])
                self.assertEqual(value, python_result(entry), where)
                self.assertEqual(text, printed[entry["id"]], where)
                self.assertEqual({fold["path"] for fold in view["folds"]} >= set(entry.get("fold", [])), True, where)
                for answer in entry["answer"]:
                    first, last = places[answer]
                    self.assertFalse([1 for start, end in hidden if start <= last and first <= end], (where, answer))
        self.assertEqual(shown, set(entries))
        # Each case's tab, about line and call are the ones in examples.json.
        html = (BUILD / "reference/index.html").read_text(encoding="utf-8")
        for name, entries in EXAMPLES["returns"].items():
            anchor = FUNCTIONS[name]
            tabs = re.findall(rf'<label for="{anchor}-examples-\d+" data-tab="">(.*?)</label>', html)
            self.assertEqual(tabs, [entry["tab"] for entry in entries] if len(entries) > 1 else [], name)
            for entry in entries:
                about = entry["about"].replace("{{count}}", str(len(decline.processors()))).replace("`", "")
                self.assertIn(f'<p class="example-about">', html)
                self.assertIn(html_text(about), [html_text(re.sub("<[^>]+>", "", found)) for found in
                                                 re.findall(r'<p class="example-about">(.*?)</p>', html)], entry["id"])
                call = f"{name}()" if name == "processors" else f"{name}({json.dumps(entry['input'], ensure_ascii=False)})"
                self.assertIn(f"Call {call}", [html_text(re.sub("<[^>]+>", "", found)) for found in
                                               re.findall(r'<p class="example-input">(.*?)</p>', html)], entry["id"])

    @staticmethod
    def value_at(value, path):
        for key in path.split(".") if path else []:
            value = value[int(key)] if isinstance(value, list) else value[key]
        return value

    def test_shapes_in_prose_are_the_library_s(self):
        """Every result shape written in prose is the library's own JSON, as the Python client returns it, except the
        input notation kept on purpose. The docs page joins this check once its prose shows the library's JSON."""
        kept = {("reference/", "{returnCode}"): 1, ("reference/", "{code: string}"): 1, ("reference/", "{error}"): 1,
                ("reference/", "{code}"): 1}
        values = [python_shape(entry) for entry in EXAMPLES["shapes"]]
        for entries in EXAMPLES["returns"].values():
            for entry in entries:
                result = python_result(entry)
                values.extend(self.value_at(result, path) for path in spans(result))
        found = {}
        for page in ("reference/", "install/"):
            html = re.sub(r"<(pre|script)\b.*?</\1>", "", (BUILD / page / "index.html").read_text(encoding="utf-8"),
                          flags=re.S)
            for code in re.findall(r"<code[^>]*>(.*?)</code>", html, re.S):
                text = html_text(re.sub("<[^>]+>", "", code))
                if not text.startswith(("{", "[{")):
                    continue
                if (page, text) in kept:
                    found[page, text] = found.get((page, text), 0) + 1
                    continue
                value = json.loads(text)
                self.assertIn(value, values, (page, text))
                self.assertEqual(text, json.dumps(value, ensure_ascii=False), (page, text))
        self.assertEqual(found, kept)

    def test_returned_fields_split_keeps_every_row(self):
        """The published table of returned fields became one table per function. Every row is kept under its
        function with the same name and type, and a meaning that starts the same, or folded into its parent's."""
        old = Tables((DOCS / "reference.html").read_text(encoding="utf-8")).tables["Returned fields"]
        html = (BUILD / "reference/index.html").read_text(encoding="utf-8")
        new = {name: Tables(html).tables[f"{name}() returned fields"] for name in FUNCTIONS}
        self.assertEqual({name: len(rows) for name, rows in new.items()},
                         {"lookup": 19, "inspect": 5, "inspectBatch": 1, "detectAndInspect": 1, "decide": 7,
                          "processors": 4})
        self.assertEqual(len(old), 48)
        rows = {(name, row[0]["text"]): row for name, table in new.items() for row in table}
        added = {(name, field) for name in ("inspect", "processors") for field in ("processor", "api")}
        self.assertLessEqual(added, set(rows))
        kept = {}
        for name, field in set(rows) - added:
            self.assertNotIn(field, kept, f"{field} is in two tables")
            kept[field] = rows[name, field]
        folded = []
        for field, kind, meaning in ([cell["text"] for cell in row] for row in old):
            if row := kept.pop(field, None):
                self.assertEqual(row[1]["text"], kind, field)
                self.assertTrue(row[2]["text"].startswith(meaning), field)
                continue
            # A member folds into the row of its parent, whose meaning names it as code.
            folded.append(field)
            parent = field.split(".")[0].removesuffix("[]")
            parent_row, = [row for (_, name), row in rows.items() if name.removesuffix("[]") == parent]
            for member in field.split(" / "):
                self.assertIn(member.rsplit(".", 1)[1], parent_row[2]["code"], field)
            if field == "stops[].action":
                self.assertIn("An empty list gives no permission to retry.", parent_row[2]["text"])
        self.assertEqual((len(folded), kept), (15, {}))
        entry = json.loads((ROOT / "contracts/entry.schema.json").read_text(encoding="utf-8"))
        keys = lambda name: [key.removesuffix("[]") for key in name.split(" / ")]
        self.assertEqual(sorted(key for row in new["lookup"] for key in keys(row[0]["text"])),
                         sorted([*entry["properties"], "dataVersion"]))
        decision = json.loads((ROOT / "contracts/decision.schema.json").read_text(encoding="utf-8"))["$defs"]["Decision"]
        intro, = [found["code"] for found in Tables(html[html.index('id="decide-returns"'):], "returns-intro").paragraphs[:1]]
        self.assertEqual(sorted({key for row in new["decide"] for key in keys(row[0]["text"])} | set(intro)),
                         sorted([*decision["properties"], "primaryDecision", "stops", "report"]))

    def test_language_tabs_name_their_samples(self):
        """Each set of language tabs offers the languages in one order, labels each panel's code for its tab, and
        starts on its first tab without scripts."""
        choices = ["JavaScript", "Python", "PHP", "CLI", "MCP", "HTTP"]
        found = 0
        for path in ("index.html", "reference/index.html", "docs/index.html", "install/index.html"):
            parsed = Sets((BUILD / path).read_text(encoding="utf-8"))
            names = [radios["radios"][0]["name"] for radios in parsed.sets]
            self.assertEqual(len(names), len(set(names)), path)
            for each in parsed.sets:
                found += 1
                name = each["radios"][0]["name"]
                labels = each["labels"]
                self.assertEqual(labels, [choice for choice in choices if choice in labels], (path, name))
                self.assertEqual(labels[0], "JavaScript", (path, name))
                self.assertEqual([radio["value"] for radio in each["radios"]], labels, (path, name))
                self.assertEqual([radio["id"] for radio in each["radios"]], [f"{name}-{i}" for i in range(len(labels))])
                self.assertEqual([radio["aria-controls"] for radio in each["radios"]],
                                 [f"{name}-panel-{i}" for i in range(len(labels))])
                self.assertEqual(["checked" in radio for radio in each["radios"]],
                                 [i == 0 for i in range(len(labels))], (path, name))
                for i, tab in enumerate(labels):
                    panel = each["panels"][f"{name}-panel-{i}"]
                    code = panel["labels"][panel["numbered"][0]] if panel["numbered"] else panel["labels"][-1]
                    allowed = {tab, f"{tab} signature", *({"Shell"} if tab == "CLI" else ()),
                               *({"curl"} if tab == "HTTP" else ())}
                    self.assertTrue(code in allowed or (tab == "MCP" and code.endswith(" tool arguments")),
                                    (path, name, tab, code))
            if path == "reference/index.html":
                self.assertEqual(parsed.example_grids, 0)
                self.assertEqual([name for name in names if name.endswith("-signatures")],
                                 [f"{anchor}-signatures" for anchor in ("lookup", "inspect", "inspect-batch",
                                  "detect-and-inspect", "decide", "customer-text", "processors",
                                  "provider-operations")])
        self.assertGreater(found, 9)

    def test_menu_marks_the_methods_each_function_answers_over_http(self):
        """The API Reference's menu shows beside each function the methods of the HTTP routes its examples call."""
        html = (BUILD / "reference/index.html").read_text(encoding="utf-8")
        menu = html[html.index('id="sections"'):]
        for name, anchor in FUNCTIONS.items():
            link = re.search(rf'<a href="#{anchor}">{name}(.*?)</a>', menu)[1]
            shown = re.findall(r'<span class="method">([A-Z]+)</span>', link)
            start = html.index(f'id="{anchor}-returns"')
            end = html.index('class="call"', start) if 'class="call"' in html[start:] else len(html)
            routes = sorted(set(re.findall(r'<p class="route"><span class="method">([A-Z]+)</span>', html[start:end])))
            self.assertEqual(shown, routes, name)

    def test_old_addresses_lead_to_their_pages(self):
        published = [DOCS / "usage.html", DOCS / "reference.html",
                     *DOCS.glob("providers/*.html"), *DOCS.glob("categories/*.html")]
        self.assertEqual(self.forwarding, {file.relative_to(DOCS).as_posix() for file in published})
        for path in sorted(self.forwarding):
            page = self.pages[path]
            new = moved(BASE + path)
            with self.subTest(path=path):
                self.assertEqual(page.forward, new)
                self.assertEqual(page.head["canonical"], new)
                self.assertEqual(page.head["robots"], "noindex")
                self.assertEqual(page.refresh, "0; url=" + new.removeprefix(ORIGIN))
                self.assertEqual(page.links[None], [new])
                self.assertIn(self.reach(new), self.pages)
                # A section that moved to another page is followed there by its fragment.
                self.assertEqual(page.anchors, {anchor: BASE + target
                                                for anchor, target in MOVED_SECTIONS.get(path, {}).items()})
                for anchor in page.anchors:
                    self.assertIn(anchor, self.pages[self.reach(f"{BASE}{path}#{anchor}")].ids)
        # The old homepage address still serves the homepage. The page settles the address when it starts.
        self.assertEqual(self.reach(BASE + "index.html"), "index.html")

    def test_published_links_reach_their_pages(self):
        """Every address of the site in this repository, the README and guides included, reaches its page and anchor."""
        files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
        # The old pages are checked whole above, and the new site's own links are checked on its pages.
        generated = {"docs/index.html", "docs/usage.html", "docs/reference.html", "docs/search-index.json",
                     "docs/sitemap.xml"}
        sources = {name: (ROOT / name).read_text(encoding="utf-8", errors="replace")
                   for name in files.decode().split("\0")
                   if name and not name.startswith(("docs/providers/", "docs/categories/", "site/"))
                   and name not in generated and (ROOT / name).is_file()}
        sources.update({f"build {name}": (BUILD / name).read_text(encoding="utf-8") for name in ("llms.txt", "sitemap.xml")})
        found = set()
        for source, text in sources.items():
            for address in ADDRESS.findall(text):
                address = address.rstrip(".,;:")
                # A template, such as the old row links built from a page and an anchor.
                if "{" in address:
                    continue
                found.add(source)
                path = self.reach(address)
                with self.subTest(source=source, address=address):
                    self.assertTrue((BUILD / path).is_file())
                    if fragment := urlsplit(address).fragment:
                        self.assertIn(unquote(fragment), self.pages[path].ids)
        self.assertLessEqual({"README.md", "composer.json", "docs/llms.txt", "build llms.txt", "build sitemap.xml"}, found)

    def test_sitemap_lists_the_published_pages(self):
        new = [loc.text for loc in ElementTree.parse(BUILD / "sitemap.xml").findall("{*}url/{*}loc")]
        old = [loc.text for loc in ElementTree.parse(DOCS / "sitemap.xml").findall("{*}url/{*}loc")]
        self.assertEqual(new, sorted(new))
        self.assertEqual(sorted(new), sorted([*(moved(address) for address in old),
                                              *(BASE + page for page in ADDED_PAGES)]))
        for address in new:
            self.assertIn(self.reach(address), self.pages, address)

    def test_llms_txt_keeps_the_published_text(self):
        old = (DOCS / "llms.txt").read_text(encoding="utf-8")
        lines = (BUILD / "llms.txt").read_text(encoding="utf-8").split("\n")
        for line in ADDED_LINES:
            self.assertEqual(lines.count(line), 1, line)
            lines.remove(line)
        self.assertEqual("\n".join(lines), ADDRESS.sub(lambda match: moved(match[0]), old))

    def test_install_page_reads_its_sources(self):
        """The install page shows each command as its guide publishes it, at the version the README pins."""
        page = self.pages["install/index.html"]
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        registration = (ROOT / "skills/decline/references/registration.md").read_text(encoding="utf-8")
        attestation = (ROOT / "docs/release-attestation.md").read_text(encoding="utf-8")
        commands = [*re.findall(r"^\| (?:JavaScript|Python|PHP) \| `([^`]+)`", readme, re.M),
                    *re.findall(r"`(npm install decline@npm:[^`]+)`", readme),
                    *code_blocks(readme, "Install from a local checkout"), *code_blocks(readme, "Command line"),
                    *code_blocks(readme, "MCP"), code_blocks(readme, "Local HTTP API")[1],
                    *re.findall(r"^```\w*\n(.*?)\n```$", registration + attestation, re.M | re.S)]
        self.assertEqual(len(commands), 17)
        for command in commands:
            self.assertIn(command, page.code)
        pin, = re.findall(r"@pwngh/decline@(\S+)", "".join(code_blocks(readme, "MCP")))
        code = "\n".join(page.code)
        self.assertEqual(set(re.findall(r"@pwngh/decline@([\w.-]+)", code)), {pin})
        self.assertEqual(set(re.findall(r"decline-([\w.-]+)-verification\.zip", code)), {pin})
        # Every version on the page is read from a source: the pin, the catalog, or the guide's first decide release.
        data_version = json.loads((BUILD / "catalog.json").read_text(encoding="utf-8"))["dataVersion"]
        since, = re.findall(r"`decide` needs (\S+) or later", (DOCS / "javascript.md").read_text(encoding="utf-8"))
        text = page.text("main")
        self.assertLessEqual(set(re.findall(r"(?<![\d.])\d+\.\d+\.\d+(?![\d.])", text)), {pin, data_version, since})
        self.assertEqual(f"The published packages bundle catalog {pin}." in text, pin != data_version)
        # The page names the release keys as the attestation guide does. Its advice on sharing them is for signers.
        self.assertIn("independently pinned public keys", " ".join(attestation.split()))
        self.assertIn("the two independently pinned public keys", text)
        self.assertEqual(re.findall(r"(?i)(?<!pinned )public keys[^.]*", text), [])

    def test_search_guides_reach_their_pages(self):
        """Each guide that search lists leads to a built page and anchor."""
        guides = json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))["guides"]
        self.assertIn("Install", [title for title, _, _ in guides])
        for title, path, _ in guides:
            with self.subTest(guide=title):
                target = self.reach(BASE + path)
                self.assertIn(target, self.pages)
                if fragment := urlsplit(path).fragment:
                    self.assertIn(fragment, self.pages[target].ids)

    def test_missing_addresses_get_a_page_without_scripts(self):
        html = (BUILD / "404.html").read_text(encoding="utf-8")
        page = self.pages["404.html"]
        self.assertNotIn("<script", html)
        self.assertEqual(page.head["title"], "Page not found · Decline")
        self.assertIn("Page not found", page.headings)
        self.assertEqual(page.head["robots"], "noindex")
        # GitHub Pages serves this page at every missing address, so each reference names the whole path.
        for reference in re.findall(r'\s(?:href|src)="([^"]*)"', html):
            self.assertTrue(reference.startswith(("/decline/", "https://", "#")), reference)

    def test_link_preview_image_shows_the_homepage_headline(self):
        image = (BUILD / "social-card.png").read_bytes()
        self.assertEqual(image[:16], b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        self.assertEqual(unpack_from(">II", image, 16), (1200, 630))
        # social-card/render.py stores the card's text in a PNG description, so no fonts are needed here.
        marker = b"tEXtDescription\0"
        start = image.find(marker)
        self.assertGreater(start, 0, "Run python3 -B site/social-card/render.py")
        size, = unpack_from(">I", image, start - 4)
        text = image[start + len(marker):start + 4 + size].decode("latin-1")
        count = sum(sum(profile["fields"].values()) for profile in decline.processors())
        self.assertIn(f"Tell a hold from a decline {count:,} codes. Cited next steps. Runs locally.", text,
                      "Render the image again with python3 -B site/social-card/render.py")
        self.assertIn("AUTHORIZE.NET RESPONSE 4 HELD FOR REVIEW", text)
        self.assertIn("BRAINTREE ADVICE 21 STOP_RECURRING", text)
        home = self.pages["index.html"]
        self.assertEqual(home.headings[0], "Tell a hold from a decline")
        self.assertEqual(home.head["og:image"], BASE + "social-card.png")

    def test_first_load_budget(self):
        """The homepage preloads little, and loads what reading a response needs only when it is used."""
        def size(file):
            return len(gzip.compress(file.read_bytes(), 9))

        def chunk(file):
            return re.sub(r"-[\w-]{8}(?=\.(js|css)$)", "", file.name)

        home = BUILD / "index.html"
        self.assertLessEqual(size(home), FIRST_LOAD["index.html"])
        links = re.findall(r'<link rel="(?:modulepreload|stylesheet)"[^>]* href="/decline/([^"#]+)#?"', home.read_text("utf-8"))
        preloaded = [BUILD / link for link in links]
        self.assertTrue(any(chunk(file) == "inspector.js" for file in preloaded), links)
        self.assertLessEqual(sum(map(size, preloaded)), FIRST_LOAD["preloaded"])
        for file in preloaded:
            with self.subTest(file=file.name):
                self.assertLessEqual(size(file), FIRST_LOAD.get(chunk(file), FIRST_LOAD["preloaded"]))
        for file in (BUILD / "assets").iterdir():
            if chunk(file) in LATER:
                with self.subTest(file=file.name):
                    self.assertNotIn(file, preloaded)
                    self.assertLessEqual(size(file), LATER[chunk(file)])

    def test_search_finds_every_row_on_its_page(self):
        index = json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))
        catalog = json.loads((BUILD / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["dataVersion"], index["dataVersion"])
        expected = sum(sum(profile["fields"].values()) for profile in decline.processors())
        self.assertEqual(sum(map(len, index["entriesByScope"].values())), expected)
        unlisted = {path: [i for i in page.ids if i.startswith("code:")]
                    for path, page in self.pages.items() if path.startswith("providers/")}
        for scope, rows in index["entriesByScope"].items():
            processor, api, field = scope.split("|")
            name, path = index["scopes"][scope]
            for code, *values in rows:
                result = decline.lookup({"processor": processor, "api": api, "field": field, "code": code})
                self.assertEqual(values, [result["reason"], result["processorText"], result["baseAction"],
                                          result["audience"], result["errorKind"], result["cardStatus"]])
                ids = unlisted[path + "index.html"]
                anchor = row_id(processor, api, field, code)
                self.assertIn(anchor, ids, f"{name} {code}")
                ids.remove(anchor)
        self.assertEqual({path: ids for path, ids in unlisted.items() if ids}, {})


def html_text(text):
    """Text as a page's HTML holds it, with its entities read."""
    from html import unescape  # noqa: PLC0415
    return " ".join(unescape(text).split())


def row_id(*parts):
    """The id of a code's row: its catalog key, escaped as the pages escape it."""
    return "code:" + ":".join(quote(part, safe="-_.~").replace("%", "~") for part in parts)


if __name__ == "__main__":
    unittest.main()
