"""Authenticate retry copies against the original observation job's file digests."""
import json
import os
from hashlib import sha256
from pathlib import Path
import re
from shutil import copyfile
import sys

from observe_authorizenet import SOURCE, read_bytes, read_observation, unique_keys

REPORT = "authorizenet-report.json"
SNAPSHOT = "observation.json"
FILES = (REPORT, SNAPSHOT)
STAMP = re.compile(r"([0-9a-f]{64})-([0-9a-f]{64})")
MARKER = "Preserve retry copy "


def verify_report(path, observation):
    report = json.loads(read_bytes(path), object_pairs_hook=unique_keys)
    if (not isinstance(report, dict) or report.get("source") != SOURCE or report.get("processor") != "authorize.net"
            or report.get("observedAt") != observation["observedAt"]
            or report.get("currentDigest") != observation["digest"]
            or report.get("status") not in ("initial", "reset", "changed", "unchanged")):
        raise ValueError("report does not describe this completed observation")
    return report


def pair_stamp(directory):
    verify_report(directory / REPORT, read_observation(directory / SNAPSHOT))
    return "-".join(sha256(read_bytes(directory / name)).hexdigest() for name in FILES)


def job_stamp(jobs):
    stamps = {step["name"][len(MARKER):] for job in jobs if job["name"] == "audit / observe"
              for step in job.get("steps", ()) if step["conclusion"] == "success"
              and step["name"].startswith(MARKER)}
    if not stamps:
        return ""
    if len(stamps) != 1 or not STAMP.fullmatch(next(iter(stamps))):
        raise ValueError("workflow attempts record inconsistent retry digests")
    return stamps.pop()


def stage(mode, saved, cache, destination, *, stamp, cache_hit):
    if mode not in {"previous", "replay"}:
        raise ValueError("unknown recovery mode")
    if stamp and not STAMP.fullmatch(stamp):
        raise ValueError("invalid recorded observation digests")
    hashes = dict(zip(FILES, stamp.split("-"))) if stamp else {}
    files = {}
    for name in (FILES if mode == "replay" else (SNAPSHOT,)):
        path = saved / name
        if not path.is_file():
            if not (cache_hit and stamp and (cache / name).is_file()):
                raise ValueError(f"missing {name}; original and verified retry copy unavailable")
            path = cache / name
        if stamp and sha256(read_bytes(path)).hexdigest() != hashes[name]:
            raise ValueError(f"{name} differs from its original workflow digest")
        files[name] = path
    observation = read_observation(files[SNAPSHOT])
    if mode == "replay":
        verify_report(files[REPORT], observation)
    else:
        destination /= "previous"
    destination.mkdir(parents=True, exist_ok=True)
    for name, path in files.items():
        copyfile(path, destination / name)


if __name__ == "__main__":
    if sys.argv[1:] == ["stage"]:
        stage(os.environ["MODE"], Path("saved"), Path("audit-retry"), Path("."),
              stamp=os.environ["STAMP"], cache_hit=os.environ["CACHE_HIT"] == "true")
    elif sys.argv[1:] == ["seal"]:
        directory = Path("audit-retry")
        directory.mkdir(exist_ok=True)
        for name in FILES:
            copyfile(name, directory / name)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"stamp={pair_stamp(directory)}", file=output)
    else:
        sys.exit("expected stage or seal")
