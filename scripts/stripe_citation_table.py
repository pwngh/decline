"""Read the anchored identifier cells in Stripe's server-rendered error-code directory."""
from collections import Counter
from html.parser import HTMLParser
import re
from xml.etree.ElementTree import TreeBuilder


class DirectoryParser(HTMLParser):
    """Retain table structure, decoded text and document-wide anchor multiplicity."""
    tags = {"table", "tr", "th", "td", "code"}
    ignored = {"nav", "script", "style", "template"}

    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.tree = TreeBuilder()
        self.tree.start("document", {})
        self.table_depth = 0
        self.ignored_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids[attrs["id"]] += 1
        if tag in self.ignored:
            self.ignored_depth += 1
        if self.ignored_depth:
            return
        if tag == "table":
            self.table_depth += 1
        if self.table_depth and tag in self.tags:
            self.tree.start(tag, {"id": attrs.get("id")})

    def handle_endtag(self, tag):
        if self.ignored_depth:
            if tag in self.ignored:
                self.ignored_depth -= 1
        elif self.table_depth and tag in self.tags:
            if self.tree.end(tag).tag != tag:
                raise ValueError("unbalanced Stripe directory table")
            if tag == "table":
                self.table_depth -= 1

    def handle_data(self, data):
        if self.table_depth and not self.ignored_depth:
            self.tree.data(data)

    def identifiers(self):
        if self.table_depth:
            raise ValueError("incomplete Stripe directory table")
        self.tree.end("document")
        tables = [table for table in self.tree.close().findall("table")
                  if any(["".join(cell.itertext()).strip() for cell in row.findall("th")]
                         == ["Error code", "Description"] for row in table.findall("tr"))]
        if len(tables) != 1:
            raise ValueError("expected one Stripe Error code / Description table")
        cells = {}
        for row in tables[0].findall("tr"):
            if [cell.tag for cell in row] != ["td", "td"]:
                continue
            first = row[0]
            codes = first.findall("code")
            if len(codes) == 1 and (anchor := first.get("id")):
                value = "".join(codes[0].itertext())
                if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", value) and "".join(first.itertext()).strip() == value:
                    cells[anchor] = value
        if not cells:
            raise ValueError("Stripe directory has no recognizable anchored identifier cells")
        return cells
