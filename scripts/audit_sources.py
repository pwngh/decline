"""Reproduce every provider profile from its current publisher sources and report the ones that need review."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
# A profile that shares a script with another one is selected by its flag.
VARIANTS = {
    "build_affinipay.py": ("--events", "--occurrences"),
    "build_dwolla.py": ("--events",),
    "build_plaid.py": ("--webhooks",),
    "build_usaepay.py": ("--php",),
}
# Each monitor runs separately so a changed table cannot hide an unavailable specification.
MONITORS = {
    "stripe": ("fields", "advice", "declines"),
    "adyen": ("fields", "advice"),
    "checkout": ("fields", "advice"),
}
# These scripts assemble packages, pages or reports. They reproduce no provider profile.
TOOLING = {"build_changelog.py", "build_docs.py", "build_python.py", "build_release.py", "build_types.py"}
UNAVAILABLE = re.compile(
    r"HTTP Error (?:408|429|5[0-9]{2})|timed out|URLError|Temporary failure|Connection (?:refused|reset)|"
    r"Name or service not known|nodename nor servname|RemoteDisconnected|IncompleteRead", re.I)
TIMEOUT = 150


def checkers():
    """List each provider checker with the flag that selects its profile."""
    commands = []
    for script in sorted(SCRIPTS.glob("build_*.py")):
        if script.name in TOOLING:
            continue
        name = script.stem.removeprefix("build_")
        commands.append((name, [script.name, "--check"]))
        for flag in VARIANTS.get(script.name, ()):
            commands.append((f"{name} {flag}", [script.name, flag, "--check"]))
    for provider, sources in MONITORS.items():
        for source in sources:
            commands.append((f"{provider} {source}", [f"monitor_{provider}.py", source, "--check"]))
    return commands


def run_checker(arguments):
    try:
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / arguments[0]), *arguments[1:]], cwd=ROOT,
                                capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "timed out"
    lines = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
    return result.returncode, lines[-1] if lines else ""


def classify(returncode, detail):
    """A source that cannot be read gives no evidence of a change."""
    if returncode == 0:
        return "verified"
    if returncode is None or UNAVAILABLE.search(detail):
        return "unavailable"
    return "review"


def audit(run=run_checker, commands=None, workers=8):
    commands = checkers() if commands is None else commands
    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(lambda command: run(command[1]), commands))
    # Publisher pages drop the occasional request when every checker runs at once. Ask again, one at a time.
    for index, (_, arguments) in enumerate(commands):
        if classify(*outcomes[index]) == "unavailable":
            outcomes[index] = run(arguments)
    checks = []
    for (name, arguments), (returncode, detail) in zip(commands, outcomes):
        checks.append({"name": name, "command": "python3 -B scripts/" + " ".join(arguments),
                       "status": classify(returncode, detail), "detail": detail[:300]})
    summary = {status: sum(check["status"] == status for check in checks)
               for status in ("verified", "review", "unavailable")}
    review = sorted((check["name"], check["detail"]) for check in checks if check["status"] == "review")
    report = {"dataVersion": json.loads((ROOT / "data/catalog.json").read_bytes())["dataVersion"],
              "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "status": next(status for status in ("review", "unavailable", "verified") if summary[status] or status == "verified"),
              "summary": summary, "checks": checks}
    if review:
        # One review issue covers one distinct set of changed sources.
        report["fingerprint"] = sha256(json.dumps(review, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the machine-readable report")
    args = parser.parse_args()
    report = audit()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        counts = report["summary"]
        print(f"Catalog {report['dataVersion']} at {report['observedAt']}: {counts['verified']} verified, "
              f"{counts['review']} to review, {counts['unavailable']} unavailable")
        for check in report["checks"]:
            if check["status"] != "verified":
                print(f"{check['status']}: {check['name']}: {check['detail']}")
    return int(report["status"] != "verified")


if __name__ == "__main__":
    raise SystemExit(main())
