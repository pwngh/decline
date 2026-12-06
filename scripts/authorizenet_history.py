"""Select a saved Authorize.net observation across default-branch workflow attempts."""
import json
import os
from pathlib import Path
import re
import subprocess

from authorizenet_retry import FILES, REPORT, SNAPSHOT, job_stamp
from observe_authorizenet import read_observation


def eligible(run, branch, repository_id):
    return (run["event"] in {"schedule", "workflow_dispatch"} and run["head_branch"] == branch
            and (run.get("head_repository") or {}).get("id") == repository_id)


def completed(jobs, before_attempt=None):
    for job in jobs:
        if job["name"] != "audit / observe" or (before_attempt and job["run_attempt"] >= before_attempt):
            continue
        if job["conclusion"] == "success" or job_stamp([job]):
            return True
        # A runner can be cancelled or fail cleanup after it successfully persisted the observation.
        if any(step["name"] == "Save completed Authorize.net observation" and step["conclusion"] == "success"
               for step in job.get("steps", ())):
            return True
    return False


def select_mode(runs, jobs_for, *, repository_id, branch, run_id, run_number, attempt, reset):
    if attempt > 1 and completed(jobs_for(run_id), before_attempt=attempt):
        return "replay", run_id
    for run in sorted(runs, key=lambda item: item["run_number"], reverse=True):
        if run["id"] == run_id or not eligible(run, branch, repository_id):
            continue
        jobs = jobs_for(run["id"])
        if not completed(jobs):
            if run["conclusion"] == "success" and not any(job["name"] == "audit / observe" for job in jobs):
                raise ValueError("successful workflow has no observation job in its history")
            continue
        if run["run_number"] >= run_number:
            raise ValueError("a newer observation exists; start a fresh dispatch")
        return ("reset", None) if reset else ("previous", run["id"])
    return ("reset" if reset else "initial"), None


def recover_legacy(value, source, runs, jobs_for, download, saved, context):
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)/([0-9a-f]{64})", value)
    if not match or int(match[1]) != source:
        raise ValueError("recovery must identify the missing run, substitute run, and independently verified digest")
    seed = int(match[2])
    trusted = {run["id"]: run for run in runs if eligible(run, context["branch"], context["repository_id"])}
    if (seed not in trusted or source not in trusted or trusted[seed]["run_number"] >= trusted[source]["run_number"]
            or not completed(jobs_for(seed))):
        raise ValueError("recovery requires an earlier completed observation from the same default-branch workflow")
    download(seed, "authorizenet-observation", saved)
    if read_observation(saved / SNAPSHOT)["digest"] != match[3]:
        raise ValueError("substitute observation differs from the independently verified feed digest")
    return seed


def prepare(runs, jobs_for, artifacts_for, download, *, saved, recovery="", **context):
    mode, source = select_mode(runs, jobs_for, **context)
    result = {"mode": mode, "source": source or "", "stamp": "", "missing_report": False,
              "missing_observation": False, "recovered_from": ""}
    # A full rerun retains the original dispatch inputs but must replay its own completed pair.
    if mode == "replay":
        recovery = ""
    if recovery and mode != "previous":
        raise ValueError("legacy recovery requires a fresh comparison with a missing baseline")
    if source is None:
        return result
    jobs = jobs_for(source)
    # Only attempts that already persisted an observation can supply its stamp.
    result["stamp"] = job_stamp([job for job in jobs if (mode != "replay" or job["run_attempt"] < context["attempt"])
                                 and completed([job])])
    available = {artifact["name"] for artifact in artifacts_for(source) if not artifact["expired"]}
    for name in (FILES if mode == "replay" else (SNAPSHOT,)):
        artifact = "authorizenet-report" if name == REPORT else "authorizenet-observation"
        if artifact in available:
            download(source, artifact, saved)
        else:
            result["missing_report" if name == REPORT else "missing_observation"] = True
    if recovery:
        if result["stamp"] or not result["missing_observation"]:
            raise ValueError("explicit legacy recovery only applies to a missing pre-retry-copy observation")
        result["recovered_from"] = recover_legacy(recovery, source, runs, jobs_for, download, saved, context)
    return result


def pages(endpoint, key, **params):
    args = ["gh", "api", "--method", "GET", "--paginate", "--slurp", endpoint, "-F", "per_page=100"]
    for name, value in params.items():
        args.extend(["-f", f"{name}={value}"])
    result = json.loads(subprocess.check_output(args))
    return [item for page in result for item in page[key]]


def main():
    env = os.environ
    repo, branch = env["GITHUB_REPOSITORY"], env["GITHUB_REF_NAME"]
    api = f"repos/{repo}/actions"
    runs = pages(f"{api}/workflows/authorizenet-audit.yml/runs", "workflow_runs", branch=branch)

    def jobs(run_id):
        return pages(f"{api}/runs/{run_id}/jobs", "jobs", filter="all")

    def download(run_id, name, directory):
        subprocess.run(["gh", "run", "download", str(run_id), "--repo", repo,
                        "--name", name, "--dir", directory], check=True)

    def artifacts(run_id):
        return pages(f"{api}/runs/{run_id}/artifacts", "artifacts")

    result = prepare(runs, jobs, artifacts, download, saved=Path("saved"), recovery=env.get("RECOVERY", ""),
                     repository_id=int(env["GITHUB_REPOSITORY_ID"]), branch=branch, run_id=int(env["GITHUB_RUN_ID"]),
                     run_number=int(env["GITHUB_RUN_NUMBER"]), attempt=int(env["GITHUB_RUN_ATTEMPT"]),
                     reset=env["RESET"] == "true")
    if result["source"]:
        url = f"{env['GITHUB_SERVER_URL']}/{repo}/actions/runs"
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"Selected completed observation: [{result['source']}]({url}/{result['source']}).", file=summary)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for key, value in result.items():
            print(f"{key}={str(value).lower() if isinstance(value, bool) else value}", file=output)


if __name__ == "__main__":
    main()
