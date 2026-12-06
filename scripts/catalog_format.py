"""Build and read the indexed on-disk catalog."""
from itertools import chain
import json

SCOPE_FIELDS = ("processor", "api", "field")


def build_catalog(version, processors, rows):
    sources = []
    ids = {}
    scopes = {}
    for row in rows:
        parts = tuple(row[name] for name in SCOPE_FIELDS)
        if any(not part or "|" in part for part in parts):
            raise ValueError(f"Invalid scope: {parts!r}")
        scope = scopes.setdefault("|".join(parts), {"exact": {}, "ranges": []})
        source_ids = []
        for source in row["sources"]:
            key = json.dumps(source, ensure_ascii=False, sort_keys=True)
            if key not in ids:
                ids[key] = len(sources)
                sources.append(source)
            source_ids.append(ids[key])
        stored = {key: value for key, value in row.items() if key != "sources"}
        stored["sourceIds"] = source_ids
        code = row["code"]
        if "codeRange" in row:
            scope["ranges"].append(stored)
        elif code in scope["exact"]:
            raise ValueError(f"Duplicate exact entry: {parts!r}, {code!r}")
        else:
            scope["exact"][code] = stored
    return {"dataVersion": version, "processors": processors, "sources": sources, "entriesByScope": scopes}


def catalog_entries(catalog):
    """Iterate hydrated rows for tools that work across scopes."""
    sources = catalog["sources"]
    for scope, group in catalog["entriesByScope"].items():
        exact = ((code, row, False) for code, row in group["exact"].items())
        ranges = ((row["code"], row, True) for row in group["ranges"])
        for code, row, is_range in chain(exact, ranges):
            _check_identity(scope, code, row, is_range)
            yield hydrate_entry(row, sources)


def exact_catalog_entry(catalog, parts, code):
    """Read a stored exact entry and restore the public citation objects."""
    scope = "|".join(parts)
    group = catalog["entriesByScope"].get(scope)
    row = group["exact"].get(code) if group is not None else None
    if row is not None:
        _check_identity(scope, code, row, False)
        return hydrate_entry(row, catalog["sources"])


def hydrate_entry(row, sources):
    source_ids = row["sourceIds"]
    if not all(type(index) is int and 0 <= index < len(sources) for index in source_ids):
        raise ValueError(f"Invalid source reference for {row['processor']}, {row['code']}")
    return {**{name: value for name, value in row.items() if name != "sourceIds"},
            "sources": [sources[index] for index in source_ids]}


def _check_identity(scope, code, row, is_range):
    if ("|".join(row[name] for name in SCOPE_FIELDS) != scope or row["code"] != code
            or ("codeRange" in row) != is_range):
        raise ValueError(f"Invalid stored entry for {scope}, {code}")


def catalog_collection(catalog, name):
    """Project a provider builder's rows or declared profiles."""
    return catalog_entries(catalog) if name == "entries" else catalog[name]
