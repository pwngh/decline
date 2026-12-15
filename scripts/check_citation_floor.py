"""Require descriptive evidence on new or edited rows. Read the PR base catalog from stdin."""

from pathlib import Path
import re
import sys
import unicodedata

from diff_catalog import parse_snapshot

CATALOG = Path(__file__).resolve().parents[1] / "data/catalog.json"
LABELS = {"code", "field", "value", "response", "error", "status", "result", "enum", "type", "id",
          "processor", "gateway", "api", "name", "description", "message", "means"}
WORD = re.compile(r"(?<![\w.])[^\W\d_]{2,}(?!\w|\.[^\W\d_])")


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")


def has_description(entry, quote):
    """A minimum shape check. The citation audit separately tests source text and placement."""
    literals = [entry["processor"], entry["api"], entry["field"], entry["code"], *entry.get("codeRange", {}).values()]
    identifiers = set(LABELS)
    for value in literals:
        text = normalize(value)
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
        identifiers.update(re.findall(r"[^\W_]+", (text + " " + spaced).casefold()))

    text = normalize(quote).strip()
    # A publisher's explicit mapping can carry meaning in a single word, e.g. "1 = Approved".
    mapping = re.fullmatch(re.escape(entry["code"]) + r"\s*[=:-]\s*([A-Z][a-z]{2,})\.?", text)
    if mapping:
        return mapping[1].casefold() not in identifiers
    words = WORD.findall(text)
    return (len(words) >= 2 and any(c.isspace() for c in text)
            and any(word.casefold() not in identifiers for word in words))


def violations(before, after):
    # Use the changelog's hydrated identities. A source renumbering changes no evidence.
    for key, row in sorted(after.items()):
        if before.get(key) != row and not any(has_description(row, s["quote"]) for s in row["sources"]):
            yield key


def main():
    _, before, _ = parse_snapshot(sys.stdin.buffer.read(), "PR base")
    _, after, _ = parse_snapshot(CATALOG.read_bytes(), CATALOG)
    missing = list(violations(before, after))
    for key in missing:
        print("Add a descriptive source quote for", " / ".join(key), file=sys.stderr)
    print(f"{len(after)} catalog entries, {len(missing)} new or edited entries without a descriptive quote.")
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
