"""Count reachable codes in one field and verify its exact entries and decimal ranges."""
import re


def field_count(rows, pattern):
    exact = set()
    ranges = []
    allowed = re.compile(pattern, re.ASCII)
    for row in rows:
        code = row["code"]
        if "codeRange" not in row:
            if code in exact or not allowed.fullmatch(code):
                raise ValueError(f"Duplicate or unreachable exact code: {code}")
            exact.add(code)
            continue
        bounds = row["codeRange"]
        if not isinstance(bounds, dict) or set(bounds) != {"first", "last"}:
            raise ValueError(f"Invalid range for {code}")
        first, last = bounds["first"], bounds["last"]
        if (not isinstance(first, str) or not isinstance(last, str) or not re.fullmatch("[0-9]{1,128}", first)
                or not re.fullmatch("[0-9]{1,128}", last) or len(first) != len(last) or code != first or first > last):
            raise ValueError(f"Invalid decimal range for {code}")
        width = len(first)
        if pattern != f"[0-9]{{{width}}}" and any(
                not allowed.fullmatch(str(n).zfill(width)) for n in range(int(first), int(last) + 1)):
            raise ValueError(f"Range {first}-{last} contains unreachable codes")
        ranges.append((width, first, last))

    count = len(exact)
    previous = None
    for width, first, last in sorted(ranges):
        if previous and width == previous[0] and first <= previous[1]:
            raise ValueError(f"Overlapping code ranges at {first}")
        overrides = sum(len(code) == width and code.isascii() and code.isdigit() and first <= code <= last
                        for code in exact)
        count += int(last) - int(first) + 1 - overrides
        previous = (width, last)
    return count
