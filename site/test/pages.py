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
MOVED_SECTIONS = {"usage.html": {"container": "install/", "http-pins": "install/", "local-api": "install/"}}
# A moved section whose new page tells it in its own words: each sentence of the old one, in order, with the text
# that says it there, or None for a sentence the new page leaves out. Its id and code arrive unchanged.
REWRITTEN = {"local-api": {
    "Start the local API": "Run the self-hosted HTTP API",
    "Run uses example data in this tab.": None,
    "To use curl, start the server on your computer.":
        "Serve lookups, decisions and inspections to curl or any HTTP client from your own machine.",
    "GitHub Pages serves the debugger and static files only.": None,
    "Leave the API running in your first terminal.": None,
    "Use Node 22.12+ and Git.": "Node.js 22.12 or later and Git.",
    "Already in the checkout? Run npm start instead.": "Run npm start from its root instead.",
}}
# Code labels a moved section's commands now carry, like every other shell block.
RELABELED = {"Terminal 1 · Start the API": "Shell"}
# Prose a moved section changes on its new page, as (old, new, count). The lead-in to the pins commands became one
# line under each command.
MOVED_CHANGED_TEXT = {"http-pins": [
    ("From a source checkout with Python 3.9+ and Docker Compose v2 or later, run:",
     "Registers the image for its catalog version and starts the pinned gateway, from a source checkout with Python "
     "3.9+ and Docker Compose v2 or later. Looks up status 4 through the registered version’s URL.", 1)]}
# The site's address as text, in a file of any kind.
ADDRESS = re.compile(r"https://pwngh\.github\.io/decline/[^\s)\]\"'<>`\\]*")
# Wording that differs from the published pages on purpose.
REWORDED = {
    "The published 0.73.0 pin does not include decide or the 0.74.0 advice fields.":
        "Servers before 0.74.0 have no decide tool and cannot read the 0.74.0 advice fields.",
    "for the separate merchant advice 03 says": "for the separate merchant advice. Advice 03 says",
    # The menu's links sit side by side in the HTML, so their text runs together.
    "Overview & Installation": "OverviewInstall",
}
# Sentences the new pages add. The old homepage showed this one with results from these fields.
ADDED = ["This advice requires decline 0.74.0 or later. Check the installed dataVersion."]
# Links the new pages add: the menu's Install link on every page, and on the API Reference the link to each
# function's returned fields.
MENU_LINKS = [BASE + "install/"]
FUNCTIONS = {"lookup": "lookup", "inspect": "inspect", "inspectBatch": "inspect-batch",
             "detectAndInspect": "detect-and-inspect", "decide": "decide", "processors": "processors"}
ADDED_LINKS = {"reference/": [f"{BASE}reference/#{anchor}-returns" for anchor in FUNCTIONS.values()]}
# Gzipped size limits, in bytes, for the homepage's first load and for what it loads later, by chunk name. The
# preloaded sum was 154,000 until the docs pages' language choice and styles, which every page loads, added about
# 3,300 bytes to it. The inspector chunk was 15,000 until the receipt's field chips and the card's file drops,
# which work from the first paint, took it to 15,235. The preloaded sum was 157,500, the inspector
# chunk 16,000 and the run chunk 14,000 until late files and picks from an old list were dropped, and codes and
# links that do not say an outcome were offered as a choice.
FIRST_LOAD = {"index.html": 16_000, "preloaded": 158_000, "inspector.js": 16_500, "inspector.css": 3_500,
              "operations.js": 3_000, "home.js": 3_000, "home.css": 2_600}
LATER = {"run.js": 14_500, "marks.js": 6_000, "tree.js": 3_000, "panels.js": 3_000, "search-dialog.js": 6_000}
# Links the menu changes on a page, as (old, new).
NAV_CHANGED_LINKS = {"docs/": [(BASE + "docs/#http-decide", BASE + "docs/#decide")]}
# Text the menu changes on a page, as (old, new, count). The language is JavaScript, never Node.
NAV_CHANGED_TEXT = {"docs/": [("Node SDK inputs", "JavaScript SDK inputs", 1)]}

# The docs page opens with decide() and puts its parts in a new order, so it is compared part by part. A part starts
# at each heading of its main region, and the text before the first one is part "". A part keeps its prose (the
# text outside code samples and their labels), its code, the labels of its code, its previews and its links.
PARTED = {"docs/"}
# Parts that have a new heading, by their old one. The heading's change is the part's change.
RENAMED_PARTS = {"docs/": {
    "Get the next step for a code": "Get the next step for a code over HTTP",
    "Make the same decision offline": "Get a cited next step in JavaScript, Python or PHP",
    "Read the same code offline": "Read the same code in JavaScript, Python or PHP",
}}
# Parts a page adds, with their whole prose and links. decide()'s fields and examples are generated, and
# test_generated_output_is_the_library_s checks them.
NEW_PARTS = {"docs/": {"Get the next step with decide()": (
    "Get the next step with decide() decide() takes a gateway response with its processor, or one field and its "
    "code. Its parameters are in the API Reference.", [BASE + "reference/#decide"])}}
# The hint that went before each command that calls the local API. One line under each command says what it does.
HINT = "Terminal 2 · Start the local API first"
# Text a part changes on purpose, as (old, new, count). Each old text occurs exactly count times in its part.
CHANGED_PARTS_TEXT = {"docs/": {
    "": [("Look up the code in the field that produced it. The local HTTP API and offline clients return the same "
          "match.",
          "Get the next step for a gateway response, or for one code in the field that produced it, with its "
          "sources. The JavaScript, Python and PHP clients run locally and return the same match as the "
          "self-hosted HTTP API. The curl examples call the self-hosted API at http://127.0.0.1:3000. To start it, "
          "see Install.", 1)],
    "REST request": [(HINT, "Looks up Authorize.net response code 4 by its exact field.", 1)],
    "Discover codes and vocabulary": [(HINT, "Lists Braintree’s codes by field, then the vocabulary.", 1)],
    "Get the next step for a code over HTTP": [
        (HINT, "Gets the next step for Nacha return R24.", 1),
        ('An unmapped code returns 404 with reason: "unknown" and the catalog version.',
         'An unmapped code returns 404 with {"reason": "unknown", "dataVersion": "0.74.0"}.', 1)],
    "Get a cited next step in JavaScript, Python or PHP": [
        (HINT, "Decides Authorize.net response code 4 with AVS result A.", 1)],
    "Get the primary decision from a response": [
        (HINT, "Sends the same response to POST /v1/decide.", 1),
        ('A decision that requires an unsupported rule has error: "decision_unavailable".',
         'A decision that requires an unsupported rule has {"error": "decision_unavailable"}.', 1)],
    "Inspect a response over HTTP": [(HINT, "", 1)],
    "Inspect a batch": [(HINT, "Inspects a held transaction and a null item in one request.", 1),
                        ('{error: "invalid_input"}', '{"error": "invalid_input"}', 2)],
    "Detect the operation and inspect": [
        (HINT, "Prints authorizeNet.transaction, ambiguous_operation and unrecognized_operation. Sends a response "
               "with one matching operation, one with two, and one with none.", 1)],
    "Use Decline with an MCP client": [
        ("Use Node 22.12 or later. Choose one client. The first npx run may download the package. The server "
         "handles requests locally over stdio.",
         "The server runs locally over stdio with Node.js 22.12 or later. The first npx run may download the "
         "package.", 1),
        ("For Cursor or Claude Desktop, merge this entry into your existing mcpServers configuration. Keep other "
         "servers in place.",
         "Adds the server to Codex, then shows its entry. Adds the server to Claude Code at user scope, then shows "
         "its entry. Merge this entry into mcpServers in Cursor’s MCP settings or Claude Desktop’s advanced "
         "configuration.", 1),
        ("For a local install or the optional agent skill, follow the registration guide.",
         "For a local installation or the agent skill, see Install.", 1)],
    # MCP tool arguments are inputs, so words name them.
    "Read all the signals": [
        ("inspect_batch takes {items} and returns {results} in the same order. detect_and_inspect takes {response} "
         "and reports",
         "inspect_batch takes an items array and returns a results array in the same order. detect_and_inspect "
         "takes the parsed response and reports", 1)],
    # "Offline" is for installs with no network.
    "Choose the right Node SDK input": [
        ("CI runs each official SDK against offline replies.", "CI runs each official SDK against fixture replies.",
         1),
        ("Keep SDK objects, projected fields and offline unknowns out of logs and prompts.",
         "Keep SDK objects, projected fields and unmapped codes out of logs and prompts.", 1)],
    "Field decision": [
        ('An unmapped code returns {reason: "unknown", dataVersion}. Invalid input returns {error: "invalid_input", '
         'issue}, where issue identifies the problem with the field request. An unsupported rule returns '
         '{error: "decision_unavailable"}.',
         'An unmapped code returns {"reason": "unknown", "dataVersion": "0.74.0"}. Invalid input adds an issue that '
         'identifies the problem with the field request, as in {"error": "invalid_input", "issue": '
         '"field_required"}. An unsupported rule returns {"error": "decision_unavailable"}.', 1)],
    "Decision for the primary field": [
        ('An unsupported rule returns {error: "decision_unavailable"}.',
         'An unsupported rule returns {"error": "decision_unavailable"}.', 1)],
}}
# Text a page changes in several of its parts, as (old, new, count): count is for the whole page. The previews that
# repeat a result shape now show the library's JSON for it.
CHANGED_EVERYWHERE = {"docs/": [
    ('An unmapped code returns {reason: "unknown", code, dataVersion}. Invalid input returns {error: "invalid_input"}.',
     'An unmapped code returns its code, as in {"reason": "unknown", "code": "04", "dataVersion": "0.74.0"}. '
     'Invalid input returns {"error": "invalid_input"}.', 3),
    ('For an unmapped code, the signal’s result is {reason: "unknown", code, dataVersion}. For an invalid code, its '
     'result is {error: "invalid_input"}.',
     'For an unmapped code, the signal’s result keeps the code, as in {"reason": "unknown", "code": '
     '"UNMAPPED_TEST_CODE", "dataVersion": "0.74.0"}. For an invalid code, its result is {"error": "invalid_input"}.',
     6),
    ('Invalid input returns {error: "invalid_input"}. If the processor requires an operation and it is omitted, '
     '{error: "operation_required", operations} lists the available operations.',
     'Invalid input returns {"error": "invalid_input"}. If the processor requires an operation and it is omitted, '
     'the result lists the available operations, as in {"error": "operation_required", "operations": '
     '["transaction", "getTransactionDetails", "acceptJs"]} for Authorize.net.', 3),
]}
# Code a part changes on purpose: samples inserted at a position with their label, and samples rewritten in place.
# check_docs_programs_print_what_the_library_returns in snippets.py runs each of them. A part with code changes
# compares its previews as a set.
CODE_CHANGES = {"docs/": {
    "Get the primary decision from a response": {"inserted": {1: "Python", 2: "PHP"}},
    "Detect the operation and inspect": {"rewritten": [0, 1, 2]},
}}
# Links a part changes, as (old, new): None for a link it adds or removes. The hints linked to the section that left.
HINT_LINK = BASE + "docs/#local-api"
CHANGED_LINKS = {"docs/": {
    "": [(None, BASE + "install/#local-api")],
    **{part: [(HINT_LINK, None)] for part in (
        "REST request", "Discover codes and vocabulary", "Get the next step for a code over HTTP",
        "Get a cited next step in JavaScript, Python or PHP", "Get the primary decision from a response",
        "Inspect a response over HTTP", "Inspect a batch", "Detect the operation and inspect")},
    "Use Decline with an MCP client": [
        ("https://github.com/pwngh/decline/blob/main/skills/decline/references/registration.md",
         BASE + "install/#mcp-local")],
}}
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
# "Offline" is for installs with no network, so the decision path is just supported.
NEW_TRIGGERS = {**TRIGGERS, "decision_unavailable": "The entry or context requires rule evaluation outside the "
                                                    "supported decision path."}
CHANGED_TEXT = {"reference/": [(f"{TRIGGERS[name]} {old}", f"{NEW_TRIGGERS[name]} {new}", 2)
                               for name, (old, new) in ERROR_FIELDS.items()]}
# Parts of a published page a new page replaces, from the first text up to the second, with the text that takes
# their place. The old returned fields table now sits under each call, which test_returned_fields_split_keeps_every_row
# checks row by row.
REPLACED = {"reference/": [("Output Fields, Enums & Error Shapes Returned fields ", " Enum values Select a value",
                            "Output Fields, Enums & Error Shapes Returned fields Each call lists its returned fields "
                            "and examples under it: lookup, inspect, inspectBatch, detectAndInspect, decide and "
                            "processors.")]}
# Text the site's llms.txt words differently from the published one, as (old, new). The library's own llms.txt
# (scripts/build_docs.py) takes the same words later: then each old text is gone, this check fails, and the entry
# goes.
LLMS_REWORDED = [
    ("> Offline payment response lookup.", "> Payment response lookup that runs locally."),
    ("Offline clients and the self-hosted HTTP API.", "JavaScript, Python and PHP clients and the self-hosted HTTP API."),
]
# Lines llms.txt adds to the published one.
ADDED_LINES = ["- [Install](https://pwngh.github.io/decline/install/): Package managers, offline installs, the "
               "command line, MCP and the self-hosted HTTP API."]


def silent(tag, attrs):
    """Whether an element's text is left out of a page's text.

    The published pages add Copy buttons and example results with scripts, or hide a control until its script runs.
    None of that is in their HTML. The new pages add each function's returned fields and examples, a label for each
    tab of a set, and the HTTP methods beside the functions in the menu.
    """
    return (tag in ("script", "style", "title") or (tag == "button" and "hidden" in attrs)
            or attrs.get("class") in ("copy", "result", "returns", "method") or "data-tab" in attrs)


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
            self._open.append((tag, region, silent(tag, attrs)))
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


class Parts(HTMLParser):
    """The main region of a page in parts: one at each h2 or h3, and part "" before the first.

    Each part has its heading's text as its key, the id of its heading or of the section the heading opens, its
    prose (the text outside code samples and their labels), its code, the label of each code sample, its previews
    and its links. A heading inside a code sample's label starts no part: the old pages labelled some samples with
    an h3.
    """

    def __init__(self, html, address):
        super().__init__()
        self.address = address
        self.parts = []
        self._open, self._section, self._heading = [], None, None
        self._start("", None, None)
        self.feed(html)
        for part in self.parts:
            part["key"] = " ".join(part["key"].split())
            part["prose"] = " ".join("".join(part["prose"]).split())
            part["labels"] = [" ".join(label.split()) for label in part["labels"]]

    def _start(self, tag, anchor, section):
        self.parts.append({"key": "", "tag": tag, "id": anchor, "section": section, "prose": [], "code": [],
                           "labels": [], "previews": [], "links": []})

    def _inside(self, what):
        return any(what in entry for entry in self._open)

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        classes = attrs.get("class", "")
        if tag not in VOID:
            kinds = {kind for kind, found in (("main", tag == "main"), ("silent", silent(tag, attrs)),
                                              ("label", classes == "code-head"), ("pre", tag == "pre")) if found}
            self._open.append((tag, *kinds))
        if not self._inside("main"):
            return
        quiet = self._inside("silent")
        part = self.parts[-1]
        if tag == "section":
            self._section = attrs.get("id", "")
        if tag in ("h2", "h3") and not quiet and not self._inside("label"):
            self._start(tag, attrs.get("id"), self._section if self._open[-2][0] == "section" else None)
            self._heading = len(self._open)
            part = self.parts[-1]
        if quiet:
            return
        if tag not in INLINE and not self._inside("label") and not self._inside("pre"):
            part["prose"].append(" ")
        if classes == "code-head":
            part["labels"].append("")
        if tag == "pre":
            part["code"].append("")
        if preview := attrs.get("data-fields") or attrs.get("data-field-preview"):
            part["previews"].append("fields-" + preview)
        if "explained" in classes.split():
            part["previews"].append(attrs["popovertarget"])
        if tag == "a" and "href" in attrs:
            part["links"].append(urljoin(self.address, attrs["href"]))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self._heading == len(self._open):
            self._heading = None
        if tag == "section":
            self._section = None
        quiet, label, pre = self._inside("silent"), self._inside("label"), self._inside("pre")
        self._open.pop()
        if self._inside("main") and not (quiet or label or pre) and tag not in INLINE:
            self.parts[-1]["prose"].append(" ")

    def handle_data(self, data):
        if not self._inside("main") or self._inside("silent"):
            return
        part = self.parts[-1]
        if self._inside("label"):
            part["labels"][-1] += data
        elif self._inside("pre"):
            part["code"][-1] += data
        else:
            part["prose"].append(data)
            if self._heading is not None:
                part["key"] += data

    def keyed(self):
        """The parts by key. Each key occurs once."""
        keys = [part["key"] for part in self.parts]
        assert len(keys) == len(set(keys)), f"{self.address} repeats a heading: {keys}"
        return {part["key"]: part for part in self.parts}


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
                          "notes": {}, "depth": len(self._open)}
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
        if tag == "span" and classes == ["l"] and self._part in ("pre", "summary") and "data-note" in attrs:
            # Lines are counted from 1, and the line being read is the last one so far.
            self._view["notes"][len(self._view["lines"]) + self._view["lines"][-1].count("\n")] = attrs["data-note"]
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
                regions = [("nav", MENU_LINKS)]
                if page in PARTED:
                    self.compare_parts(page, Parts(html, old.address), Parts((BUILD / page / "index.html").read_text(
                        encoding="utf-8"), new.address))
                else:
                    self.assertEqual(new.explained, old.explained)
                    self.assertEqual(new.code, old.code)
                    regions.append(("main", ADDED_LINKS.get(page, [])))
                for region, links in regions:
                    text = old.text(region)
                    for before, after in REWORDED.items():
                        text = text.replace(before, after)
                    changes = CHANGED_TEXT if region == "main" else NAV_CHANGED_TEXT
                    for before, after, count in changes.get(page, []):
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
                    changed = dict(NAV_CHANGED_LINKS.get(page, [])) if region == "nav" else {}
                    self.assertEqual(found, [changed.get(link, link) for link in (
                        moved(link, new.address) for link in old.links[region])])
            # A moved section keeps its id, its code and every sentence on its new page.
            for anchor, target in sections.items():
                with self.subTest(path=path, section=anchor):
                    _, arrived = cut((BUILD / target / "index.html").read_text(encoding="utf-8"), [anchor])
                    if anchor in REWRITTEN:
                        self.compare_rewritten(anchor, f"<main>{cut_out[anchor]}</main>",
                                               f"<main>{arrived[anchor]}</main>", old.address, BASE + target)
                        continue
                    before = Page(f"<main>{cut_out[anchor]}</main>", old.address)
                    after = Page(f"<main>{arrived[anchor]}</main>", BASE + target)
                    self.assertEqual(after.ids, before.ids)
                    self.assertEqual(after.code, before.code)
                    self.assertEqual(after.explained, before.explained)
                    # Its prose, apart from the changes named for it, and the label of each command.
                    parts = [Parts(f"<main>{html}</main>", address).parts for html, address in (
                        (cut_out[anchor], old.address), (arrived[anchor], BASE + target))]
                    prose = [" ".join(part["prose"] for part in each if part["prose"]) for each in parts]
                    for old_text, new_text, count in MOVED_CHANGED_TEXT.get(anchor, []):
                        self.assertEqual(prose[0].count(old_text), count, old_text)
                        prose[0] = prose[0].replace(old_text, new_text)
                    self.assertEqual(prose[1], prose[0])
                    labels = [[label for part in each for label in part["labels"]] for each in parts]
                    self.assertEqual(labels[1], labels[0])
                    self.assertEqual([unquote_plus(link) for link in after.links["main"]],
                                     [moved(link, after.address) for link in before.links["main"]])

    def compare_parts(self, page, old, new):
        """The main region of a published page against its new one, part by part, allowing only the changes named
        in the tables above."""
        before, after = old.keyed(), new.keyed()
        renamed = RENAMED_PARTS.get(page, {})
        added = NEW_PARTS.get(page, {})
        self.assertEqual(set(after) - {renamed.get(key, key) for key in before}, set(added), page)
        for key, (prose, links) in added.items():
            self.assertEqual((after[key]["prose"], after[key]["code"], after[key]["links"]), (prose, [], links), key)
        everywhere = CHANGED_EVERYWHERE.get(page, [])
        for old_text, _, count in everywhere:
            self.assertEqual(sum(part["prose"].count(old_text) for part in before.values()), count, old_text)
        for key, part in before.items():
            name = renamed.get(key, key)
            self.assertIn(name, after, f"{page} lost the part {key}")
            found = after[name]
            with self.subTest(page=page, part=name):
                # Prose.
                text = part["prose"]
                if name != key:
                    self.assertTrue(text.startswith(key + " "), key)
                    text = name + text.removeprefix(key)
                for old_text, new_text in REWORDED.items():
                    text = text.replace(old_text, new_text)
                for old_text, new_text, _ in everywhere:
                    text = text.replace(old_text, new_text)
                for old_text, new_text, count in CHANGED_PARTS_TEXT.get(page, {}).get(name, []):
                    self.assertEqual(text.count(old_text), count, old_text)
                    text = text.replace(old_text, new_text)
                shown = found["prose"]
                for sentence in ADDED:
                    shown = shown.replace(sentence + " ", "")
                self.assertEqual(shown, " ".join(text.split()))
                # Code, the label of each sample, and the previews in it.
                changes = CODE_CHANGES.get(page, {}).get(name, {})
                code, labels = list(part["code"]), list(part["labels"])
                for position, label in sorted(changes.get("inserted", {}).items()):
                    code.insert(position, found["code"][position])
                    labels.insert(position, label)
                for position in changes.get("rewritten", []):
                    self.assertNotEqual(found["code"][position], code[position], position)
                    code[position] = found["code"][position]
                self.assertEqual(found["code"], code)
                self.assertEqual(found["labels"], labels)
                if changes:
                    self.assertEqual(set(found["previews"]), set(part["previews"]))
                else:
                    self.assertEqual(found["previews"], part["previews"])
                # Links.
                links = [moved(link, new.address) for link in part["links"]]
                for old_link, new_link in CHANGED_LINKS.get(page, {}).get(name, []):
                    if old_link is None:
                        links.append(new_link)
                        continue
                    self.assertEqual(links.count(old_link), 1, old_link)
                    if new_link is None:
                        links.remove(old_link)
                    else:
                        links[links.index(old_link)] = new_link
                self.assertEqual([unquote_plus(link) for link in found["links"]], links)

    def compare_rewritten(self, anchor, old_html, new_html, old_address, new_address):
        """A section that moved to a page that tells it in its own words: its ids and code arrive, each of its
        sentences is said there or left out on purpose, and its commands keep their labels or take a new one."""
        self.assertLessEqual(set(Page(old_html, old_address).ids), set(Page(new_html, new_address).ids))
        old, new = Parts(old_html, old_address), Parts(new_html, new_address)
        prose = lambda parts: " ".join(part["prose"] for part in parts.parts if part["prose"])
        sentences = REWRITTEN[anchor]
        self.assertEqual(prose(old), " ".join(sentences))
        for sentence, said in sentences.items():
            if said is not None:
                self.assertIn(said, prose(new), sentence)
        samples = lambda parts: [pair for part in parts.parts for pair in zip(part["code"], part["labels"])]
        arrived = dict(samples(new))
        for code, label in samples(old):
            self.assertEqual(arrived.get(code), RELABELED.get(label, label), code)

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

    def test_docs_outline(self):
        """The docs page opens with decide(), then its decisions, lookups, inspections and the MCP server, each
        command labelled as before. The recipes, the contract and the previews follow as they were published."""
        html = (BUILD / "docs/index.html").read_text(encoding="utf-8")
        parts = Parts(html, BASE + "docs/").parts
        # An h2 is named by its own id or by the id of the section it opens.
        outline = [(part["tag"], part["section"] if part["tag"] == "h2" and not part["id"] else part["id"],
                    part["key"], part["labels"]) for part in parts]
        js = ["JavaScript", "Python", "PHP"]
        self.assertEqual(outline[:15], [
            ("", None, "", []),
            ("h2", "decide", "Get the next step with decide()", []),
            ("h3", "response-decision", "Get the primary decision from a response", [*js, "curl"]),
            ("h3", "offline-decide", "Get a cited next step in JavaScript, Python or PHP",
             [*js, "Held transaction with AVS"]),
            ("h3", "http-decide", "Get the next step for a code over HTTP", ["Nacha return"]),
            ("h2", "rest-request", "REST request", ["HTTP", "curl"]),
            ("h2", "", "Read the same code in JavaScript, Python or PHP", js),
            ("h2", "catalog-discovery", "Discover codes and vocabulary", ["curl"]),
            ("h2", "http-inspect", "Inspect a response over HTTP", ["curl"]),
            ("h2", "inspect-batch", "Inspect a batch", [*js, "curl"]),
            ("h2", "inspect-detect", "Detect the operation and inspect", [*js, "curl"]),
            ("h2", "mcp", "Use Decline with an MCP client", ["Codex", "Claude Code", "Cursor and Claude Desktop"]),
            ("h3", None, "Try two questions", []),
            ("h3", None, "Read all the signals", []),
            ("h2", "official-sdks", "Using with official provider SDKs", []),
        ])
        self.assertEqual(re.findall(r'<h1 id="page-heading">(.*?)</h1>', html), ["API &amp; Client Usage"])
        published, _ = cut((DOCS / "usage.html").read_text(encoding="utf-8"), MOVED_SECTIONS["usage.html"])
        old = [part["key"] for part in Parts(published, BASE + "usage.html").parts]
        self.assertEqual([part["key"] for part in parts[14:]], old[old.index("Using with official provider SDKs"):])
        # decide() comes first: its section holds the page's first table and first result.
        main = html[html.index("<main"):]
        decide = main.index('<section id="decide">')
        self.assertEqual(main.index("<section"), decide)
        self.assertLess(decide, main.index("<table"))
        self.assertLess(main.index("<table"), main.index('id="response-decision"'))
        self.assertLess(main.index("json-view"), main.index('id="response-decision"'))
        self.assertNotIn('id="local-api"', html)
        self.assertNotIn("start-first", html)
        self.assertNotIn("Start the local API first", html)

    def test_decided_lines_name_their_field(self):
        """In decide()'s results, each line that holds an action carries the field and code that decided it, as the
        Python client finds them: a stop's from its signal in the report. No other line and no other result has one."""
        decided = []
        for entry in EXAMPLES["returns"]["decide"]:
            result = python_result(entry)
            notes = {}
            if "stops" in result:
                primary = result["primaryDecision"]
                if primary and "action" in primary:
                    notes["primaryDecision.action"] = f"decided by {primary['field']} {primary['code']}"
                for i, stop in enumerate(result["stops"]):
                    signal = result["report"]["signals"][stop["signalIndex"]]
                    notes[f"stops.{i}.action"] = f"decided by {signal['field']} {signal['result']['code']}"
            elif "action" in result:
                notes["action"] = f"decided by {result['field']} {result['code']}"
            decided.append((result, notes))
            decided.append((transported(result), notes))
        self.assertIn("decided by merchantAdviceCode 21", str(decided))
        for path in ("docs/index.html", "reference/index.html", "install/index.html"):
            for view in JsonViews((BUILD / path).read_text(encoding="utf-8")).views:
                value = json.loads("\n".join(view["lines"]))
                expected = next(({spans(value)[at][0]: note for at, note in notes.items()}
                                 for result, notes in decided if result == value), {})
                self.assertEqual(view["notes"], expected, (path, view["label"]))

    @staticmethod
    def value_at(value, path):
        for key in path.split(".") if path else []:
            value = value[int(key)] if isinstance(value, list) else value[key]
        return value

    def test_shapes_in_prose_are_the_library_s(self):
        """Every result shape written in prose is the library's own JSON, as the Python client returns it, except the
        input and import notation kept on purpose."""
        kept = {("reference/", "{returnCode}"): 1, ("reference/", "{code: string}"): 1, ("reference/", "{error}"): 1,
                ("reference/", "{code}"): 1, ("docs/", "{ PlaidError }"): 1}
        values = [python_shape(entry) for entry in EXAMPLES["shapes"]]
        for entries in EXAMPLES["returns"].values():
            for entry in entries:
                result = python_result(entry)
                values.extend(self.value_at(result, path) for path in spans(result))
        found = {}
        for page in ("docs/", "reference/", "install/"):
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
            # Each set is a choice of language, so no page shows its samples side by side.
            self.assertEqual(parsed.example_grids, 0, path)
            if path == "install/index.html":
                self.assertEqual([name for name in names if name.endswith("-language")], ["packages-language"])
            if path == "docs/index.html":
                self.assertEqual([name for name in names if name.endswith("-language")],
                                 [f"{name}-language" for name in ("response-decision", "offline-decide", "hold",
                                  "inspect-batch", "inspect-detect", "stripe-exceptions")])
            if path == "reference/index.html":
                self.assertEqual([name for name in names if name.endswith("-signatures")],
                                 [f"{anchor}-signatures" for anchor in ("lookup", "inspect", "inspect-batch",
                                  "detect-and-inspect", "decide", "customer-text", "processors",
                                  "provider-operations")])
        self.assertGreater(found, 9)

    def test_status_menus_name_each_status_once(self):
        """Each HTTP call lists the statuses its route answers once each, with a dot for success or failure. A route
        that reads its query lists no unexpected_query, which only routes without one answer."""
        menus = 0
        for path in ("docs/index.html", "reference/index.html"):
            html = (BUILD / path).read_text(encoding="utf-8")
            for route in re.finditer(r'<p class="route"><span class="method">([A-Z]+)</span> <code>([^<]*)</code>', html):
                name = re.escape(re.search(r'name="([^"]+-status)"', html[route.end():])[1])
                statuses = re.findall(rf'<input type="radio" id="{name}-\d+"[^>]* value="([^"]+)"', html)
                dots = re.findall(rf'<label for="{name}-\d+" data-tab=""><span class="(status-dot [a-z]+)"', html)
                where = (path, route[1], route[2], name)
                menus += 1
                self.assertEqual(len(statuses), len(set(statuses)), where)
                self.assertEqual(dots, ["status-dot ok" if int(status[:3]) < 400 else "status-dot fail"
                                        for status in statuses], where)
                if (route[1], route[2]) == ("GET", "/v1/decide"):
                    self.assertNotIn("400 unexpected_query", statuses, where)
        self.assertGreater(menus, 20)

    def test_calls_lead_to_the_api_and_the_inspector(self):
        """Every curl call says which address it calls and where to start the API. The decide() and inspect()
        examples lead to the homepage inspector, with nothing in the address."""
        line = ('<p class="code-line">Calls the self-hosted API at <code>http://127.0.0.1:3000</code>. To start it, '
                'see <a href="/decline/install/#local-api">Install</a>.</p>')
        try_it = '<p class="try-it"><a href="/decline/">Try it with your own response</a></p>'
        for path, functions in (("docs/index.html", ["decide"]), ("reference/index.html", list(FUNCTIONS))):
            # React marks where one text node ends and the next begins.
            html = (BUILD / path).read_text(encoding="utf-8").replace("<!-- -->", "")
            self.assertEqual(html.count(line), html.count('<p class="route">'), path)
            self.assertEqual(html.count("Try it with your own response"), html.count(try_it), path)
            for name in functions:
                anchor = FUNCTIONS[name]
                # A function's examples run up to the next heading.
                start = html.index(f'id="{anchor}-example')
                end = min(html.find(tag, start) % len(html) for tag in ("<h2", "<h3"))
                self.assertEqual(html[start:end].count(try_it), int(name in ("decide", "inspect")), (path, name))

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
        for before, after in LLMS_REWORDED:
            self.assertEqual(old.count(before), 1, before)
            old = old.replace(before, after)
        self.assertEqual("\n".join(lines), ADDRESS.sub(lambda match: moved(match[0]), old))

    def test_offline_means_no_network(self):
        """Every page and llms.txt say the clients run locally. "Offline" is left for installs with no network, and
        for a processor's own text that says it."""
        kept = ["Offline installs", "offline installs", "Install offline", "--offline", "an offline npm install",
                "declined the transaction offline"]
        texts = {"llms.txt": (BUILD / "llms.txt").read_text(encoding="utf-8")}
        for file in BUILD.rglob("index.html"):
            page = Page(file.read_text(encoding="utf-8"), BASE)
            texts[file.relative_to(BUILD).as_posix()] = page.text("nav") + " " + page.text("main")
        for name, text in texts.items():
            for phrase in kept:
                text = text.replace(phrase, "")
            self.assertEqual(re.findall(r"[^.]*\boffline\b[^.]*", text, re.I), [], name)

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

    def test_a_file_loaded_later_can_fail_and_load_again(self):
        """Each file the inspector loads later imports only what the homepage has loaded, or a file loaded before it."""
        def imports(file):
            return {BUILD / "assets" / name for name in re.findall(r'(?:from|import)\s*"\./([\w.-]+\.js)"', file.read_text("utf-8"))}

        def chunk(file):
            return re.sub(r"-[\w-]{8}\.js$", "", file.name)

        links = re.findall(r'<link rel="modulepreload"[^>]* href="/decline/([^"#]+)"', (BUILD / "index.html").read_text("utf-8"))
        loaded, new = set(), {BUILD / link for link in links}
        while new:
            loaded |= new
            new = set().union(*map(imports, new)) - loaded
        later = ("catalog", "engine", "inspect-client-action", "inspect-main", "marks", "nearest", "panels", "run", "tree")
        found = {chunk(file): sorted(map(chunk, imports(file) - loaded))
                 for file in (BUILD / "assets").glob("*.js") if file not in loaded and chunk(file) in later}
        # Each pair here is loaded in order: by warmUp in inspector.tsx, or by the second file itself, as nearest and tree.
        self.assertEqual(found, {**{name: [] for name in later}, "engine": ["catalog"], "inspect-main": ["inspect-client-action"],
                                 "marks": ["run"], "nearest": ["run"], "tree": ["panels"]})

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
