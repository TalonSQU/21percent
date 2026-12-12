import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_activate import DEPLOYMENTS
from maximus_stage import INITIAL_DIGEST
from maximus_stage_recovery import stamp
from maximus_version_safety import INITIAL_VERSION
from maximus_rollback_recovery import (
    ROLLBACK_SHA, ROLLBACK_RUN, ROLLBACK_JOB, ROLLBACK_WORKFLOW, ROLLBACK_PATH,
    ROLLBACK_STEP, ROLLBACK_START, ROLLBACK_END, RECOVERY_RUN, RECOVERY_JOB,
    RECOVERY_WORKFLOW, RECOVERY_PATH, RECOVERY_STEP, PREVIOUS_DEPLOYMENT, PREVIOUS_CREATED,
    TARGET, verify_failed_rollback, recover_rollback)
from repository_maintenance import REPO

MAIN = "a" * 40
DEPLOY = "12345678-1234-1234-1234-123456789abc"
OTHER = "22345678-1234-1234-1234-123456789abc"
ABSENT = {"identity": True, "url": "", "has_custom_certificate": False, "pending_update_count": 0}
START, END = stamp(ROLLBACK_START), stamp(ROLLBACK_END)


class RollbackRecovery(unittest.TestCase):
    def fixtures(self):
        runs, jobs = {}, {}
        for run_id, job_id, workflow, path, conclusion, name in (
            (RECOVERY_RUN, RECOVERY_JOB, RECOVERY_WORKFLOW, RECOVERY_PATH, "success", "recovery"),
            (ROLLBACK_RUN, ROLLBACK_JOB, ROLLBACK_WORKFLOW, ROLLBACK_PATH, "failure", "activation")):
            runs[run_id] = {"id": run_id, "run_attempt": 1, "workflow_id": workflow,
                            "path": path, "event": "workflow_dispatch", "head_sha": ROLLBACK_SHA,
                            "head_branch": "main", "status": "completed", "conclusion": conclusion,
                            "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
            common = {"run_id": run_id, "run_attempt": 1, "head_sha": ROLLBACK_SHA, "status": "completed"}
            if name == "recovery":
                steps = [{"name": RECOVERY_STEP, "status": "completed", "conclusion": "success",
                          "started_at": "2026-12-12T18:01:30Z", "completed_at": "2026-12-12T18:01:50Z"}]
            else:
                steps = [{"name": s, "status": "completed",
                          "conclusion": "failure" if s == ROLLBACK_STEP else "skipped",
                          "started_at": ROLLBACK_START, "completed_at": ROLLBACK_END}
                         for s in ("Read-only Telegram readiness before activation",
                                   "Inspect staged version without Telegram credentials",
                                   "Activate exact staged version once", "Verify active version without bot token",
                                   ROLLBACK_STEP)]
            jobs[run_id] = {"total_count": 2, "jobs": [common | {"name": "gate", "conclusion": "success"},
                            common | {"name": name, "id": job_id, "conclusion": conclusion, "steps": steps}]}
        def request(path, **kw):
            if path == "branches/main":
                return {"commit": {"sha": MAIN}}
            if path == "git/ref/tags/v0.1.97":
                return {"object": {"type": "commit", "sha": ROLLBACK_SHA}}
            parts = path.split("/")
            return runs[int(parts[2])] if len(parts) == 3 else jobs[int(parts[2])]
        def command(*args):
            return {("rev-parse", "HEAD"): MAIN, ("rev-list", "--first-parent", MAIN): MAIN+"\n"+ROLLBACK_SHA,
                    ("show", ROLLBACK_SHA+":VERSION"): "0.1.97"}[args]
        return runs, jobs, request, command

    def execute(self, request, command):
        with patch("maximus_rollback_recovery.exact_pass", return_value=1) as ci:
            result = verify_failed_rollback(MAIN, request=request, command=command,
                first_origin=lambda *a, **k: (stamp("2026-12-12T17:25:45Z"), stamp("2026-12-12T17:26:05Z")))
        self.assertEqual(ci.call_count, 3)
        return result

    def test_exact_historical_chain(self):
        _, _, request, command = self.fixtures()
        self.assertEqual(self.execute(request, command), (START, END))

    def test_wrong_failed_or_recovered_origin(self):
        for run_id, changes in ((ROLLBACK_RUN, {"conclusion": "success"}),
                                (RECOVERY_RUN, {"conclusion": "failure"}),
                                (ROLLBACK_RUN, {"run_attempt": 2})):
            runs, _, request, command = self.fixtures()
            runs[run_id].update(changes)
            with self.assertRaises(Refuse):
                self.execute(request, command)
        _, jobs, request, command = self.fixtures()
        jobs[ROLLBACK_RUN]["jobs"][1]["steps"][-1]["completed_at"] = ROLLBACK_START
        with self.assertRaises(Refuse):
            self.execute(request, command)

    def exercise(self, *, changed=False, telegram=ABSENT, prior_ok=True, verify_ok=True, detail_ok=True):
        calls = []
        def row(identifier, created, version):
            return {"id": identifier, "created_on": created, "strategy": "percentage", "source": "api",
                    "versions": [{"version_id": version, "percentage": 100}]}
        def read(path):
            calls.append(path)
            if path == DEPLOYMENTS + "/" + PREVIOUS_DEPLOYMENT:
                return {"result": row(PREVIOUS_DEPLOYMENT, PREVIOUS_CREATED,
                                      TARGET if prior_ok else INITIAL_VERSION)}
            if path == DEPLOYMENTS + "?per_page=1":
                ident = OTHER if changed and calls.count(path) == 2 else DEPLOY
                return {"result": {"deployments": [row(ident, "2026-12-12T18:09:12Z", INITIAL_VERSION)]}}
            self.assertIn(path, (DEPLOYMENTS + "/" + DEPLOY, DEPLOYMENTS + "/" + OTHER))
            return {"result": row(path.split("/")[-1], "2026-12-12T18:09:12Z",
                                  INITIAL_VERSION if detail_ok else TARGET)}
        result = recover_rollback(read, lambda: telegram, lambda: None, TARGET, MAIN,
            origin=lambda _: (START, END), provenance=lambda *a: {"target": TARGET, "module_sha256": INITIAL_DIGEST},
            inventory=lambda *a: None, verify=lambda *a, **k: verify_ok)
        self.assertEqual(len(calls), 6)
        return result

    def test_disabled_recovery_does_not_claim_acknowledgement(self):
        result = self.exercise()
        self.assertEqual(result["status"], "DISABLED_READBACK_VERIFIED")
        self.assertEqual(result["deployment_id"], DEPLOY)
        self.assertEqual(result["previous_deployment_id"], PREVIOUS_DEPLOYMENT)
        self.assertFalse(result["write_acknowledgement_verified"])
        self.assertFalse(result["webhook_registered"])

    def test_changed_deployment_prior_webhook_or_probe_refused(self):
        for kwargs in ({"changed": True}, {"telegram": ABSENT | {"url": "https://example.invalid"}},
                       {"prior_ok": False}, {"verify_ok": False}, {"detail_ok": False}):
            with self.assertRaises(Refuse):
                self.exercise(**kwargs)


if __name__ == "__main__":
    unittest.main()
