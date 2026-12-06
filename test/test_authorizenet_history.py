"""Regressions for selecting saved observations across GitHub Actions attempts."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from authorizenet_history import prepare, select_mode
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
            return observe(json.dumps(feed).encode(), {"dataVersion": "test", "entries": []},
                           previous, False, "2026-12-05T00:00:00+00:00")

        _, first = sample("A")
        forward, second = sample("B", first)
        runs = [workflow_run(10), workflow_run(11, conclusion="failure")]
        jobs = {10: [observe_job()], 11: [observe_job(), notify_job("failure")]}
        context = {"repository_id": 7, "branch": "main", "run_id": 20, "run_number": 20,
                   "attempt": 1, "reset": False}
        download = Mock()
        mode, run_id = prepare(runs, jobs.__getitem__, download, **context)
        self.assertEqual((mode, run_id), ("previous", 11))
        download.assert_called_once_with(11, "authorizenet-observation", "previous")
        reversal, _ = sample("A", {10: first, 11: second}[run_id])
        self.assertEqual((reversal["status"], reversal["previousDigest"], reversal["currentDigest"]),
                         ("changed", forward["currentDigest"], forward["previousDigest"]))

        download = Mock(side_effect=FileNotFoundError("B's artifact expired"))
        with self.assertRaises(FileNotFoundError):
            prepare(runs, jobs.__getitem__, download, **context)
        download.assert_called_once_with(11, "authorizenet-observation", "previous")
        download.reset_mock()
        context["reset"] = True
        self.assertEqual(prepare(runs, jobs.__getitem__, download, **context), ("reset", None))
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
        download = Mock(side_effect=[None, FileNotFoundError("own observation was deleted")])
        with self.assertRaises(FileNotFoundError):
            prepare(runs, jobs.__getitem__, download, repository_id=7, branch="main", run_id=11,
                    run_number=11, attempt=2, reset=False)
        self.assertEqual(download.call_args_list, [call(11, "authorizenet-report", "."),
                                                  call(11, "authorizenet-observation", ".")])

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
