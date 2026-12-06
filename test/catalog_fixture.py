"""Build indexed snapshots for synthetic catalog tests."""
from catalog_format import build_catalog


def fixture_catalog(rows, processors=(), version="fixture"):
    return build_catalog(version, list(processors), ({"sources": [], **row} for row in rows))
