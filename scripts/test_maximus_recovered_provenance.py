import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_stage import INITIAL_DIGEST
from maximus_version_safety import INITIAL_VERSION
from maximus_stage_recovery import STAGE_RUN, STAGE_JOB
from maximus_recovered_provenance import (RECOVERY_SHA, RECOVERY_PATH, RECOVERY_WORKFLOW,
    verify_recovered_provenance, verify_activation_provenance)
from repository_maintenance import REPO
from test_maximus_stage import TARGET

MAIN = "a" * 40
RECORD = {"source_sha": RECOVERY_SHA, "run_id": 123, "attempt": 1, "job_id": 456,
          "initial_id": INITIAL_VERSION, "target_id": TARGET, "digest": INITIAL_DIGEST,
          "created": "2026-12-12T10:36:15.100+00:00",
          "failed_stage_run": STAGE_RUN, "failed_stage_job": STAGE_JOB}


class RecoveredProvenance(unittest.TestCase):
    def fixtures(self):
        run = {"id": 123, "run_attempt": 1, "workflow_id": RECOVERY_WORKFLOW,
               "path": RECOVERY_PATH, "event": "workflow_dispatch", "head_branch": "main",
               "head_sha": RECOVERY_SHA, "status": "completed", "conclusion": "success",
               "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        job = {"run_id": 123, "run_attempt": 1, "head_sha": RECOVERY_SHA,
               "status": "completed", "conclusion": "success"}
        jobs = {"total_count": 2, "jobs": [job | {"name": "gate", "id": 789},
                job | {"name": "recovery", "id": 456, "steps": [
                    {"name": "Recover exact staged UUID without Cloudflare writes",
                     "status": "completed", "conclusion": "success"}]}]}
        def request(path, **kw):
            if path == "branches/main":
                return {"commit": {"sha": MAIN}}
            if path == "git/ref/tags/v0.1.95":
                return {"object": {"type": "commit", "sha": RECOVERY_SHA}}
            if path == "actions/runs/123":
                return run
            if path == "actions/runs/123/attempts/1/jobs":
                return jobs
            self.fail("unexpected request " + path)
        def command(*args):
            if args == ("rev-parse", "HEAD"):
                return MAIN
            if args == ("rev-list", "--first-parent", MAIN):
                return MAIN + "\n" + RECOVERY_SHA
            if args == ("show", RECOVERY_SHA + ":VERSION"):
                return "0.1.95"
            self.fail("unexpected git command")
        return run, jobs, request, command

    def execute(self, request, command, record=RECORD):
        with patch("maximus_recovered_provenance.verify_failed_origin") as origin, \
             patch("maximus_recovered_provenance.exact_pass", return_value=1) as ci:
            result = verify_recovered_provenance(TARGET, MAIN, record=record,
                                                 request=request, command=command)
        origin.assert_called_once_with(MAIN, request, command)
        self.assertEqual(ci.call_count, 6)
        return result

    def test_exact_record_recovery_and_failed_origin(self):
        _, _, request, command = self.fixtures()
        result = self.execute(request, command)
        self.assertTrue(result["recovered"])
        self.assertEqual(result["target"], TARGET)
        self.assertEqual(result["failed_stage_run"], STAGE_RUN)

    def test_wrong_record_refused(self):
        for record in (None, RECORD | {"digest": "c" * 64}, RECORD | {"failed_stage_job": 1},
                       RECORD | {"created": "2026-12-12T10:37:00Z"},
                       RECORD | {"run_id": True}, RECORD | {"extra": "unknown"}):
            with self.assertRaises(Refuse):
                verify_recovered_provenance(TARGET, MAIN, record=record,
                    request=lambda *_: self.fail("unexpected request"),
                    command=lambda *_: self.fail("unexpected command"))

    def test_wrong_workflow_run_or_job_refused(self):
        for update in ({"event": "pull_request"}, {"head_sha": MAIN},
                       {"workflow_id": 1}, {"run_attempt": 2}, {"conclusion": "failure"}):
            run, _, request, command = self.fixtures()
            run.update(update)
            with self.assertRaisesRegex(Refuse, "RECOVERY_RUN_NOT_VERIFIED"):
                self.execute(request, command)
        for key in ("id", "run_attempt", "head_sha", "conclusion"):
            _, jobs, request, command = self.fixtures()
            jobs["jobs"][1][key] = 999
            with self.assertRaises(Refuse):
                self.execute(request, command)
        _, jobs, request, command = self.fixtures()
        jobs["jobs"][1]["steps"][0]["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "RECOVERY_OPERATION_NOT_VERIFIED"):
            self.execute(request, command)

    def test_failed_original_incident_cannot_be_waived(self):
        _, _, request, command = self.fixtures()
        with patch("maximus_recovered_provenance.verify_failed_origin", side_effect=Refuse("ORIGIN")):
            with self.assertRaisesRegex(Refuse, "ORIGIN"):
                verify_recovered_provenance(TARGET, MAIN, record=RECORD, request=request, command=command)

    def test_no_fallback_after_recovery_refusal(self):
        with patch("maximus_recovered_provenance.RECOVERY_RECORD", RECORD), \
             patch("maximus_recovered_provenance.verify_recovered_provenance", side_effect=Refuse("RECOVERY")) as recover, \
             patch("maximus_recovered_provenance.verify_staging_provenance") as staging:
            with self.assertRaisesRegex(Refuse, "RECOVERY"):
                verify_activation_provenance(TARGET, MAIN)
            recover.assert_called_once()
            staging.assert_not_called()


if __name__ == "__main__":
    unittest.main()
