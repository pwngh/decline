"""Generate or verify the changelog for the working catalog's data version."""
import argparse
from pathlib import Path
import re
import subprocess

from diff_catalog import parse_snapshot, render_diff


ROOT = Path(__file__).resolve().parents[1]
CATALOG = "data/catalog.json"


def catalog_history():
    # A feature branch may revise a new version several times before main publishes it.
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "refs/remotes/origin/main"], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    return base.stdout.strip() if base.returncode == 0 else "HEAD"


def previous_snapshot(current, history):
    commits = subprocess.check_output(
        ["git", "log", "--first-parent", "--format=%H", history, "--", CATALOG], cwd=ROOT, text=True
    )
    for commit in commits.splitlines():
        source = f"{commit}:{CATALOG}"
        raw = subprocess.check_output(["git", "show", source], cwd=ROOT)
        snapshot = parse_snapshot(raw, source)
        if snapshot[0]["dataVersion"] != current["dataVersion"]:
            return snapshot
        if snapshot[0]["sha256"] != current["sha256"]:
            raise ValueError(f"{source} has different bytes for dataVersion {current['dataVersion']}; "
                             "assign a new dataVersion to the changed catalog")
    raise ValueError("no previous catalog version in first-parent history; "
                     "fetch more history or pass --before PREVIOUS_CATALOG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="previous catalog snapshot when history is unavailable")
    parser.add_argument("--check", action="store_true", help="report a missing or stale file without writing")
    args = parser.parse_args()
    try:
        path = ROOT / CATALOG
        after = parse_snapshot(path.read_bytes(), path)
        version = after[0]["dataVersion"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", version):
            raise ValueError(f"dataVersion cannot be used in a changelog filename: {version!r}")
        history = catalog_history() if (ROOT / ".git").exists() else None
        if args.before is not None:
            before = parse_snapshot(args.before.read_bytes(), args.before)
        elif history is not None:
            before = previous_snapshot(after[0], history)
        else:
            raise ValueError("Git history unavailable; pass --before PREVIOUS_CATALOG")
        if before[0]["dataVersion"] == version:
            raise ValueError(f"previous catalog must have a different dataVersion from {version}")
        expected = render_diff(before, after).encode("utf-8")
        output = ROOT / "api" / "changelogs" / f"{version}.json"
        if args.check:
            if not output.exists() or output.read_bytes() != expected:
                raise ValueError(f"missing or stale changelog: {output.relative_to(ROOT)}")
        else:
            # A version may reappear after intervening releases. Its old link must keep its original report.
            if history is not None:
                committed = subprocess.run(
                    ["git", "show", f"{history}:{output.relative_to(ROOT).as_posix()}"], cwd=ROOT,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                )
                if committed.returncode == 0 and committed.stdout != expected:
                    raise ValueError(f"dataVersion {version} already has a different committed changelog")
            elif output.exists() and output.read_bytes() != expected:
                raise ValueError(f"dataVersion {version} already has a different bundled changelog")
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(expected)
    except subprocess.CalledProcessError:
        parser.exit(2, f"{parser.prog}: unable to read Git history; pass --before PREVIOUS_CATALOG\n")
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
