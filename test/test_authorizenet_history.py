"""Regressions for selecting saved observations across GitHub Actions attempts."""
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
from authorizenet_history import prepare, select_mode
from authorizenet_retry import SNAPSHOT, job_stamp, stage
from observe_authorizenet import observe


def workflow_run(number, *, conclusion="success", branch="main", repository=7, event="schedule"):
    return {"id": number, "run_number": number, "conclusion": conclusion, "head_branch": branch,
            "head_repository": {"id": repository}, "event": event}


def observe_job(attempt=1, conclusion="success", upload="success"):
    return {"name": "audit / observe", "conclusion": conclusion, "run_attempt": attempt,
            "steps": [{"name": "Save completed Authorize.net observation", "conclusion": upload}]}


def notify_job(conclusion):
    return {"name": "audit / notify", "conclusion": conclusion, "run_attempt": 1,
            "steps": [{"name": "Open one review issue per distinct change set", "conclusion": conclusion}]}


def select(runs, jobs, *, current=20, attempt=1, reset=False):
    return select_mode(runs, lambda run_id: jobs.get(run_id, []), repository_id=7, branch="main",
                       run_id=current, run_number=current, attempt=attempt, reset=reset)


class AuthorizeNetHistory(unittest.TestCase):
    def test_feed_reversion_after_notification_failure(self):
        def sample(text, previous=None):
            feed = [{"code": "8", "text": text, "integration_suggestions": "", "other_suggestions": ""}]
            return observe(json.dumps(feed).encode(), fixture_catalog([], (), "test"),
                           previous, False, "2026-12-05T00:00:00+00:00")

        _, first = sample("A")
        forward, second = sample("B", first)
        runs = [workflow_run(10), workflow_run(11, conclusion="failure")]
        jobs = {10: [observe_job()], 11: [observe_job(), notify_job("failure")]}
        context = {"repository_id": 7, "branch": "main", "run_id": 20, "run_number": 20,
                   "attempt": 1, "reset": False}
        artifacts = Mock(return_value=[{"name": "authorizenet-observation", "expired": False}])
        download = Mock()
        saved = Path("saved")
        result = prepare(runs, jobs.__getitem__, artifacts, download, saved=saved, **context)
        self.assertEqual((result["mode"], result["source"]), ("previous", 11))
        download.assert_called_once_with(11, "authorizenet-observation", saved)
        reversal, _ = sample("A", {10: first, 11: second}[result["source"]])
        self.assertEqual((reversal["status"], reversal["previousDigest"], reversal["currentDigest"]),
                         ("changed", forward["currentDigest"], forward["previousDigest"]))

        artifacts.return_value = []
        download.reset_mock()
        result = prepare(runs, jobs.__getitem__, artifacts, download, saved=saved, **context)
        self.assertTrue(result["missing_observation"])
        download.assert_not_called()
        context["reset"] = True
        self.assertEqual(prepare(runs, jobs.__getitem__, artifacts, download, saved=saved, **context)["mode"], "reset")
        download.assert_not_called()

    def test_saved_attempt_survives_failed_or_cancelled_full_rerun(self):
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                runs = [workflow_run(10), workflow_run(11, conclusion=conclusion)]
                jobs = {10: [observe_job()], 11: [observe_job(2, conclusion, "skipped"), observe_job(1)]}
                self.assertEqual(select(runs, jobs), ("previous", 11))
                self.assertEqual(select(runs, jobs, current=11, attempt=3), ("replay", 11))

    def test_upload_survives_failure_or_cancellation_during_cleanup(self):
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                runs = [workflow_run(10), workflow_run(11, conclusion=conclusion)]
                jobs = {10: [observe_job()], 11: [observe_job(conclusion=conclusion, upload="success")]}
                self.assertEqual(select(runs, jobs), ("previous", 11))
                self.assertEqual(select(runs, jobs, current=11, attempt=2), ("replay", 11))

    def test_deleted_own_observation_fails_replay_even_if_older_baseline_exists(self):
        runs = [workflow_run(10), workflow_run(11, conclusion="cancelled")]
        jobs = {10: [observe_job()], 11: [observe_job(conclusion="cancelled", upload="success")]}
        artifacts = lambda run_id: [{"name": "authorizenet-report", "expired": False}]
        download = Mock()
        with TemporaryDirectory() as root:
            directory = Path(root)
            result = prepare(runs, jobs.__getitem__, artifacts, download, saved=directory,
                             repository_id=7, branch="main", run_id=11, run_number=11, attempt=2, reset=False)
            self.assertTrue(result["missing_observation"])
            self.assertEqual(result["mode"], "replay")
            download.assert_called_once_with(11, "authorizenet-report", directory)
            with self.assertRaises(ValueError):
                stage("replay", directory, directory, directory, stamp="", cache_hit=False)

    def test_restores_prior_attempt_stamp_only_from_completed_observation(self):
        older = observe_job()
        stamp = "a" * 64 + "-" + "b" * 64
        older["steps"].append({"name": "Preserve retry copy " + stamp, "conclusion": "success"})
        failed = observe_job(2, "failure", "skipped")
        failed["steps"].append({"name": "Preserve retry copy " + "c" * 129, "conclusion": "failure"})
        with TemporaryDirectory() as root:
            result = prepare([workflow_run(11)], lambda _: [older, failed], lambda _: [], Mock(),
                             saved=Path(root), repository_id=7, branch="main", run_id=11, run_number=11,
                             attempt=3, reset=False)
        self.assertEqual(result["stamp"], stamp)
        self.assertTrue(result["missing_report"] and result["missing_observation"])
        self.assertEqual(job_stamp([observe_job()]), "")
        failed["steps"][-1]["conclusion"] = "success"
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            job_stamp([older, failed])

    def test_verified_copy_survives_a_later_artifact_upload_failure(self):
        stamp = "a" * 64 + "-" + "b" * 64
        job = observe_job(conclusion="failure", upload="skipped")
        job["steps"].insert(0, {"name": "Preserve retry copy " + stamp, "conclusion": "success"})
        runs = [workflow_run(10), workflow_run(11, conclusion="failure")]
        jobs = {10: [observe_job()], 11: [job]}
        for current, attempt, mode in [(11, 2, "replay"), (12, 1, "previous")]:
            with self.subTest(mode=mode):
                result = prepare(runs, jobs.__getitem__, lambda _: [], Mock(), saved=Path("saved"),
                                 repository_id=7, branch="main", run_id=current, run_number=current,
                                 attempt=attempt, reset=False)
                self.assertEqual((result["mode"], result["source"], result["stamp"]), (mode, 11, stamp))
                self.assertTrue(result["missing_observation"])
                self.assertEqual(result["missing_report"], mode == "replay")

    def test_legacy_recovery_requires_missing_target_trusted_source_and_verified_feed_digest(self):
        feed = [{"code": "8", "text": "example", "integration_suggestions": "", "other_suggestions": ""}]
        _, previous = observe(json.dumps(feed).encode(), fixture_catalog([], (), "test"),
                              None, False, "2026-12-05T00:00:00+00:00")
        runs = [workflow_run(11), workflow_run(10), workflow_run(9, branch="untrusted")]
        jobs = lambda _: [observe_job()]
        context = dict(repository_id=7, branch="main", run_id=12, run_number=12, attempt=1, reset=False)
        with TemporaryDirectory() as root:
            saved = Path(root, "saved")
            saved.mkdir()
            def download(run_id, name, directory):
                self.assertEqual((run_id, name), (10, "authorizenet-observation"))
                (directory / SNAPSHOT).write_text(json.dumps(previous), encoding="utf-8")
            def recover(value):
                return prepare(runs, jobs, lambda _: [], download, saved=saved, recovery=value, **context)
            digest = previous["digest"]
            result = recover(f"11/10/{digest}")
            self.assertEqual((result["mode"], result["source"], result["recovered_from"]), ("previous", 11, 10))
            stage("previous", saved, Path(root, "empty"), Path(root), stamp="", cache_hit=False)
            self.assertEqual(json.loads(Path(root, "previous", SNAPSHOT).read_text()), previous)
            for token in (f"11/10/{'0' * 64}", f"11/9/{digest}", f"11/11/{digest}", f"10/10/{digest}", "11/10"):
                with self.subTest(token=token), self.assertRaises(ValueError):
                    recover(token)
            # It cannot replace an intact primary.
            with self.assertRaisesRegex(ValueError, "only applies"):
                prepare(runs, jobs, lambda _: [{"name": "authorizenet-observation", "expired": False}], Mock(),
                        saved=saved, recovery=f"11/10/{digest}", **context)
            context.update(run_id=11, run_number=11, attempt=2)
            replay = recover(f"11/10/{digest}")
            self.assertEqual((replay["mode"], replay["source"], replay["recovered_from"]), ("replay", 11, ""))
            self.assertTrue(replay["missing_report"] and replay["missing_observation"])

    def test_filters_repository_branch_event_and_incomplete_jobs(self):
        runs = [workflow_run(10, event="workflow_dispatch"), workflow_run(11, conclusion="failure"),
                workflow_run(12), workflow_run(13, branch="topic"), workflow_run(14, repository=99),
                workflow_run(15, event="pull_request")]
        jobs = {run["id"]: [observe_job()] for run in runs}
        jobs[11] = [observe_job(conclusion="failure", upload="failure")]
        jobs[12] = [observe_job(conclusion="skipped", upload="skipped"), notify_job("success")]
        self.assertEqual(select(runs, jobs), ("previous", 10))
        self.assertEqual(select(runs[1:], jobs), ("initial", None))
        self.assertEqual(select(runs, jobs, reset=True), ("reset", None))

    def test_unobserved_rerun_cannot_supersede_a_newer_observation(self):
        runs = [workflow_run(10, conclusion="failure"), workflow_run(11, conclusion="failure")]
        jobs = {10: [observe_job(conclusion="failure", upload="skipped")],
                11: [observe_job(), notify_job("failure")]}
        with self.assertRaises(ValueError):
            select(runs, jobs, current=10, attempt=2)

    def test_job_history_error_cannot_select_an_older_baseline(self):
        runs = [workflow_run(11, conclusion="failure"), workflow_run(10)]
        jobs_for = Mock(side_effect=OSError("GitHub jobs unavailable"))
        with self.assertRaises((OSError, ValueError)):
            select_mode(runs, jobs_for, repository_id=7, branch="main", run_id=20,
                        run_number=20, attempt=1, reset=False)
