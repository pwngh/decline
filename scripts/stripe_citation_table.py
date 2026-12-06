"""Read the anchored identifier cells in Stripe's server-rendered error-code directory."""
from collections import Counter
from html.parser import HTMLParser
import re
from xml.etree.ElementTree import TreeBuilder


VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
IGNORED = {"nav", "noscript", "script", "style", "template"}
HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)"
                          r"\s*(?:!\s*important\s*)?(?:;|$)", re.I)


def two_column_rows(table):
    """Require two direct cells in columns one and two, including spans from earlier rows."""
    groups = [table, *(child for child in table if child.tag in {"thead", "tbody", "tfoot"})]
    for group in groups:
        rows = group.findall("tr")
        blocked_until = 0
        for index, row in enumerate(rows):
            for cell in row:
                span = (cell.get("rowspan", "1") or "").strip()
                if span != "1":
                    # Zero extends to the end of the row group. Unknown forms fail closed.
                    height = int(span) if re.fullmatch(r"[0-9]{1,5}", span) else 0
                    if height != 1:
                        blocked_until = max(blocked_until, index + height if height else len(rows))
            if (index >= blocked_until and len(row) == 2
                    and all((cell.get("colspan", "1") or "").strip() == "1" for cell in row)):
                yield group.tag, row


class DirectoryParser(HTMLParser):
    """Keep direct table structure and static text, counting fragment targets across the document."""

    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.tree = TreeBuilder()
        self.tree.start("document", {})
        self.table_depth = 0
        # A hidden element still has a document id, but template contents live in a separate fragment.
        self.stack = [("", False, False)]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        _, parent_hidden, in_template = self.stack[-1]
        if not in_template and attrs.get("id"):
            self.ids[attrs["id"]] += 1
        style = re.sub(r"/\*.*?\*/", "", attrs.get("style") or "", flags=re.S)
        hidden = parent_hidden or tag in IGNORED or "hidden" in attrs or HIDDEN_STYLE.search(style)
        if tag not in VOID:
            self.stack.append((tag, bool(hidden), in_template or tag == "template"))
        if hidden:
            if self.table_depth and not parent_hidden:
                # Preserve the column position and never join text across omitted markup.
                self.tree.start("omitted", attrs)
                self.tree.end("omitted")
            return
        if tag == "table":
            self.table_depth += 1
        if self.table_depth:
            self.tree.start(tag, attrs)
            if tag == "br":
                self.tree.data("\n")
            if tag in VOID:
                self.tree.end(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack[-1][0] != tag:
            if self.table_depth:
                raise ValueError("unbalanced Stripe directory table")
            # Optional end tags outside the tables do not contribute text to an identifier.
            for index in range(len(self.stack) - 1, 0, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    break
            return
        _, hidden, _ = self.stack.pop()
        if self.table_depth and not hidden:
            self.tree.end(tag)
            if tag == "table":
                self.table_depth -= 1

    def handle_data(self, data):
        if self.table_depth and not self.stack[-1][1]:
            self.tree.data(data)

    def identifiers(self):
        if self.table_depth:
            raise ValueError("incomplete Stripe directory table")
        self.tree.end("document")
        directories = []
        for table in self.tree.close().findall("table"):
            rows = list(two_column_rows(table))
            if any(group in {"table", "thead"} and [cell.tag for cell in row] == ["th", "th"]
                   and row.find(".//omitted") is None
                   and ["".join(cell.itertext()).strip() for cell in row] == ["Error code", "Description"]
                   for group, row in rows):
                directories.append(rows)
        if len(directories) != 1:
            raise ValueError("expected one Stripe Error code / Description table")
        cells = {}
        for group, row in directories[0]:
            if group not in {"table", "tbody"} or [cell.tag for cell in row] != ["td", "td"]:
                continue
            first = row[0]
            codes = first.findall(".//code")
            if first.find(".//omitted") is not None:
                continue
            if len(codes) == 1 and first.find(".//table") is None and (anchor := first.get("id")):
                value = "".join(codes[0].itertext())
                if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", value) and "".join(first.itertext()).strip() == value:
                    cells[anchor] = value
        if not cells:
            raise ValueError("Stripe directory has no recognizable anchored identifier cells")
        return cells
