"""Select a saved Authorize.net observation across default-branch workflow attempts."""
import json
import os
import subprocess


def completed(jobs, before_attempt=None):
    for job in jobs:
        if job["name"] != "audit / observe" or (before_attempt and job["run_attempt"] >= before_attempt):
            continue
        if job["conclusion"] == "success":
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
        if (run["id"] == run_id or run["event"] not in {"schedule", "workflow_dispatch"}
                or run["head_branch"] != branch or (run.get("head_repository") or {}).get("id") != repository_id):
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


def prepare(runs, jobs_for, download, **context):
    mode, source = select_mode(runs, jobs_for, **context)
    if mode == "previous":
        # If its artifact expired or was deleted, fail here. An older observation hides a transition.
        download(source, "authorizenet-observation", "previous")
    elif mode == "replay":
        download(source, "authorizenet-report", ".")
        download(source, "authorizenet-observation", ".")
    return mode, source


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

    mode, source = prepare(runs, jobs, download, repository_id=int(env["GITHUB_REPOSITORY_ID"]),
                           branch=branch, run_id=int(env["GITHUB_RUN_ID"]), run_number=int(env["GITHUB_RUN_NUMBER"]),
                           attempt=int(env["GITHUB_RUN_ATTEMPT"]), reset=env["RESET"] == "true")
    if source is not None:
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"Saved observation: [{source}]({env['GITHUB_SERVER_URL']}/{repo}/actions/runs/{source}).", file=summary)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"mode={mode}", file=output)


if __name__ == "__main__":
    main()
