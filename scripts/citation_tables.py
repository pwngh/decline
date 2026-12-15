"""Read the static HTML tables used by the Stripe and Dwolla citation checks."""
from collections import Counter
from html.parser import HTMLParser
import re
from xml.etree.ElementTree import TreeBuilder


VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
IGNORED = {"nav", "noscript", "script", "style", "template"}
HIDDEN_STYLE = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)"
                          r"\s*(?:!\s*important\s*)?(?:;|$)", re.I)


def table_rows(table, width):
    """Require the expected direct cells and account for spans from earlier rows."""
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
            if (index >= blocked_until and len(row) == width
                    and all((cell.get("colspan", "1") or "").strip() == "1" for cell in row)):
                yield group.tag, row


def has_header(rows, headers):
    return any(group in {"table", "thead"} and all(cell.tag == "th" for cell in row)
               and row.find(".//omitted") is None
               and ["".join(cell.itertext()).strip() for cell in row] == headers for group, row in rows)


class TableParser(HTMLParser):
    """Keep direct table structure and static text, counting fragment targets across the document."""

    def __init__(self):
        super().__init__()
        self.ids = Counter()
        self.tree = TreeBuilder()
        self.tree.start("document", {})
        self.table_depth = 0
        self.headings = {}
        self.descriptions = {}
        self.heading = None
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
        if not self.table_depth and tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading = (len(self.stack) - 1, attrs.get("id"))
        if tag == "table":
            self.table_depth += 1
        if self.table_depth:
            node = self.tree.start(tag, attrs)
            if tag == "table" and self.table_depth == 1 and self.heading:
                self.headings[node] = self.heading[1]
            if tag == "br":
                self.tree.data("\n")
            if tag in VOID:
                self.tree.end(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack[-1][0] != tag:
            if self.table_depth:
                raise ValueError("unbalanced citation table")
            # Optional end tags outside the tables do not contribute text to an identifier.
            for index in range(len(self.stack) - 1, 0, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    if self.heading and len(self.stack) < self.heading[0]:
                        self.heading = None
                    break
            return
        _, hidden, _ = self.stack.pop()
        if self.heading and len(self.stack) < self.heading[0]:
            self.heading = None
        if self.table_depth and not hidden:
            self.tree.end(tag)
            if tag == "table":
                self.table_depth -= 1

    def handle_data(self, data):
        if self.table_depth and not self.stack[-1][1]:
            self.tree.data(data)

    def description(self, anchor, code, cell):
        # Retain only the description column of a recognized identifier row.
        if cell.find(".//omitted") is None and cell.find(".//table") is None:
            self.descriptions[anchor, code] = " ".join("".join(cell.itertext()).split())

    def tables(self):
        if self.table_depth:
            raise ValueError("incomplete citation table")
        self.tree.end("document")
        return self.tree.close().findall("table")


class StripeDirectory(TableParser):
    def identifiers(self):
        directories = []
        for table in self.tables():
            rows = list(table_rows(table, 2))
            if has_header(rows, ["Error code", "Description"]):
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
                    cells[anchor] = [value]
                    self.description(anchor, value, row[1])
        if not cells:
            raise ValueError("Stripe directory has no recognizable anchored identifier cells")
        return cells


class DwollaReturns(TableParser):
    sections = {"administrative-returns", "unauthorized-returns", "general-returns"}
    headers = ["Code", "Reason & Description", "Return Time Frame", "Triggered Action(s)"]

    def identifiers(self):
        cells = {}
        for table in self.tables():
            section = self.headings.get(table)
            if section not in self.sections:
                continue
            rows = list(table_rows(table, 4))
            if self.ids[section] > 1:
                cells[section] = []
                continue
            if not has_header(rows, self.headers):
                raise ValueError(f"unrecognized Dwolla return-code table under {section}")
            if section in cells:
                raise ValueError(f"multiple Dwolla return-code tables under {section}")
            codes = []
            for group, row in rows:
                if group not in {"table", "tbody"} or not all(cell.tag == "td" for cell in row):
                    continue
                first = row[0]
                if first.find(".//omitted") is None and first.find(".//table") is None:
                    value = "".join(first.itertext()).strip()
                    if re.fullmatch(r"R[0-9]{2}", value):
                        codes.append(value)
                        self.description(section, value, row[1])
            cells[section] = codes
        if not cells:
            raise ValueError("no Dwolla return-code tables under the published section headings")
        return cells
