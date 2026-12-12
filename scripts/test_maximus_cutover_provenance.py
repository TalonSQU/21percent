import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_activate import DEPLOYMENTS
from maximus_stage import INITIAL_DIGEST
from maximus_version_safety import INITIAL_VERSION
from maximus_recovered_provenance import RECOVERY_RECORD
from maximus_cutover_provenance import (TRIAL_SHA, TRIAL_PATH, TRIAL_WORKFLOW, ALL_STEPS,
    STEP_NAMES, OPERATIONS, TRIAL_VERSION, ACTIVATION_RECOVERY_WORKFLOW, ACTIVATION_RECOVERY_PATH,
    ACTIVATION_RECOVERY_STEP, verify_cutover_provenance, verify_trial_deployment)
from maximus_activation_recovery import ORIGIN_RUN, ORIGIN_JOB
from maximus_stage_recovery import stamp
from repository_maintenance import REPO

TARGET = RECOVERY_RECORD["target_id"]
MAIN = "a" * 40
IDS = [f"{i}2345678-1234-1234-1234-123456789abc" for i in (3, 4, 5)]


class Trial(unittest.TestCase):
    def fixtures(self):
        records, runs, jobs = [], {}, {}
        for i, (operation, version) in enumerate(zip(OPERATIONS, (INITIAL_VERSION, TARGET)), start=1):
            run_id, job_id = 100+i, 200+i
            records.append({"run_id": run_id, "attempt": 1, "job_id": job_id,
                            "deployment_id": IDS[i], "version_id": version})
            runs[run_id] = {"id": run_id, "run_attempt": 1, "workflow_id": TRIAL_WORKFLOW,
                            "path": TRIAL_PATH, "event": "workflow_dispatch", "head_branch": "main",
                            "head_sha": TRIAL_SHA, "status": "completed", "conclusion": "success",
                            "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
            common = {"run_id": run_id, "run_attempt": 1, "head_sha": TRIAL_SHA,
                      "status": "completed", "conclusion": "success"}
            steps = [{"name": name, "status": "completed",
                      "conclusion": "success" if name == STEP_NAMES[operation] or
                      (operation == "activate" and name == ALL_STEPS[0]) else "skipped",
                      "started_at": f"2026-12-12T18:0{i}:00Z",
                      "completed_at": f"2026-12-12T18:0{i}:30Z"} for name in ALL_STEPS]
            jobs[run_id] = {"total_count": 2, "jobs": [common | {"name": "gate", "id": 300+i},
                            common | {"name": "activation", "id": job_id, "steps": steps}]}
        recovery = {"run_id": 100, "attempt": 1, "job_id": 200, "deployment_id": IDS[0],
                    "version_id": TARGET, "created_on": "2026-12-12T17:26:00Z",
                    "failed_run": ORIGIN_RUN, "failed_job": ORIGIN_JOB,
                    "status": "ACTIVE_READBACK_VERIFIED", "webhook_registered": False,
                    "write_acknowledgement_verified": False}
        runs[100] = {"id": 100, "run_attempt": 1, "workflow_id": ACTIVATION_RECOVERY_WORKFLOW,
                     "path": ACTIVATION_RECOVERY_PATH, "event": "workflow_dispatch", "head_branch": "main",
                     "head_sha": TRIAL_SHA, "status": "completed", "conclusion": "success",
                     "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        common = {"run_id": 100, "run_attempt": 1, "head_sha": TRIAL_SHA,
                  "status": "completed", "conclusion": "success"}
        jobs[100] = {"total_count": 2, "jobs": [common | {"name": "gate", "id": 300},
                     common | {"name": "recovery", "id": 200, "steps": [
                        {"name": ACTIVATION_RECOVERY_STEP, "status": "completed", "conclusion": "success",
                         "started_at": "2026-12-12T18:00:00Z", "completed_at": "2026-12-12T18:00:30Z"}]}]}
        record = {"source_sha": TRIAL_SHA, "target_id": TARGET, "digest": INITIAL_DIGEST,
                  "recovery": recovery, "runs": records}
        def request(path, **kw):
            if path == "branches/main":
                return {"commit": {"sha": MAIN}}
            if path == "git/ref/tags/v" + TRIAL_VERSION:
                return {"object": {"type": "commit", "sha": TRIAL_SHA}}
            if path.startswith("actions/runs/"):
                parts = path.split("/")
                return runs[int(parts[2])] if len(parts) == 3 else jobs[int(parts[2])]
            self.fail("unexpected request " + path)
        def command(*args):
            if args == ("rev-parse", "HEAD"):
                return MAIN
            if args == ("rev-list", "--first-parent", MAIN):
                return MAIN + "\n" + TRIAL_SHA
            if args == ("show", TRIAL_SHA + ":VERSION"):
                return TRIAL_VERSION
            self.fail("unexpected command")
        return record, runs, jobs, request, command

    def execute(self, record, request, command, *, proof=None):
        with patch("maximus_cutover_provenance.exact_pass", return_value=1) as ci:
            result = verify_cutover_provenance(TARGET, MAIN, record=record, request=request, command=command,
                provenance=proof or (lambda *a: {"target": TARGET, "module_sha256": INITIAL_DIGEST}),
                origin=lambda *a, **k: (stamp("2026-12-12T17:25:45Z"), stamp("2026-12-12T17:26:05Z")),
                pinned_recovery=record.get("recovery") if isinstance(record, dict) else None)
        self.assertEqual(ci.call_count, 3)
        return result

    def test_production_pin_cannot_be_substituted(self):
        record, _, _, request, command = self.fixtures()
        with self.assertRaisesRegex(Refuse, "PINNED_ACTIVATION_RECOVERY_MISMATCH"):
            verify_cutover_provenance(TARGET, MAIN, record=record, request=request, command=command)

    def test_exact_trial_and_final_deployment(self):
        record, _, _, request, command = self.fixtures()
        result = self.execute(record, request, command)
        self.assertEqual(result, {"target": TARGET, "module_sha256": INITIAL_DIGEST,
                                 "deployment_id": IDS[2], "trial_verified": True})

    def test_unpinned_or_incomplete_trial_refused(self):
        record, _, _, request, command = self.fixtures()
        for bad in (None, record | {"runs": record["runs"][:1]},
                    record | {"digest": "b" * 64}, record | {"target_id": INITIAL_VERSION}):
            with self.assertRaises(Refuse):
                self.execute(bad, request, command)

    def test_wrong_workflow_or_failed_operation_refused(self):
        for patch_run in ({"event": "pull_request"}, {"head_sha": MAIN}, {"workflow_id": 1},
                          {"run_attempt": 2}, {"conclusion": "failure"}):
            record, runs, _, request, command = self.fixtures()
            runs[101].update(patch_run)
            with self.assertRaisesRegex(Refuse, "TRIAL_RUN_NOT_VERIFIED"):
                self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        rollback = next(s for s in jobs[101]["jobs"][1]["steps"] if s["name"] == STEP_NAMES["rollback-before-webhook"])
        rollback["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "TRIAL_OPERATION_NOT_VERIFIED"):
            self.execute(record, request, command)

    def test_sequence_and_unique_deployments_required(self):
        record, _, jobs, request, command = self.fixtures()
        rollback = next(s for s in jobs[101]["jobs"][1]["steps"] if s["name"] == STEP_NAMES["rollback-before-webhook"])
        rollback["started_at"] = "2026-12-12T17:59:00Z"
        with self.assertRaisesRegex(Refuse, "TRIAL_SEQUENCE_MISMATCH"):
            self.execute(record, request, command)
        record, _, _, request, command = self.fixtures()
        record["runs"][1]["deployment_id"] = IDS[0]
        with self.assertRaisesRegex(Refuse, "TRIAL_SEQUENCE_MISMATCH"):
            self.execute(record, request, command)

    def test_recovered_origin_never_counts_as_successful_write(self):
        for changes in ({"write_acknowledgement_verified": True}, {"webhook_registered": True},
                        {"created_on": "2026-12-12T17:27:00Z"}, {"failed_job": 1},
                        {"status": "ACTIVE"}):
            record, _, _, request, command = self.fixtures()
            record["recovery"].update(changes)
            with self.assertRaises(Refuse):
                self.execute(record, request, command)
        record, runs, _, request, command = self.fixtures()
        runs[100]["conclusion"] = "failure"
        with self.assertRaisesRegex(Refuse, "ACTIVATION_RECOVERY_RUN_NOT_VERIFIED"):
            self.execute(record, request, command)

    def test_recovery_step_and_order_required(self):
        record, _, jobs, request, command = self.fixtures()
        jobs[100]["jobs"][1]["steps"][0]["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "ACTIVATION_RECOVERY_STEP_NOT_VERIFIED"):
            self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        jobs[100]["jobs"][1]["steps"][0]["completed_at"] = "2026-12-12T18:02:00Z"
        with self.assertRaisesRegex(Refuse, "TRIAL_SEQUENCE_MISMATCH"):
            self.execute(record, request, command)

    def test_staging_provenance_failure_refuses(self):
        record, _, _, request, command = self.fixtures()
        with self.assertRaisesRegex(Refuse, "TRIAL_STAGING_PROVENANCE_MISMATCH"):
            self.execute(record, request, command, proof=lambda *a: {"target": INITIAL_VERSION})

    def test_current_exact_deployment_is_required(self):
        for current in ({"id": IDS[2], "versions": [{"version_id": TARGET, "percentage": 100}]},
                        {"id": IDS[1], "versions": [{"version_id": TARGET, "percentage": 100}]},
                        {"id": IDS[2], "versions": [{"version_id": INITIAL_VERSION, "percentage": 100}]},
                        {"id": IDS[2], "versions": [{"version_id": TARGET, "percentage": 90}]}):
            def read(path):
                self.assertEqual(path, DEPLOYMENTS + "?per_page=1")
                return {"result": {"deployments": [current]}}
            if current["id"] == IDS[2] and current["versions"] == [{"version_id": TARGET, "percentage": 100}]:
                self.assertTrue(verify_trial_deployment(read, TARGET, IDS[2]))
            else:
                with self.assertRaisesRegex(Refuse, "TRIAL_DEPLOYMENT_CHANGED"):
                    verify_trial_deployment(read, TARGET, IDS[2])


    def bridge(self, *, deployment_ids=None, mains=None, proof=None, evidence=None):
        from maximus_cutover_provenance import verify_registration_worker
        calls = []
        deployments = iter(deployment_ids or [IDS[2], IDS[2]])
        branches = iter(mains or [MAIN, MAIN])
        expected = {"version": TARGET, "module_sha256": INITIAL_DIGEST,
                    "enabled": True, "bindings_verified": True,
                    "namespace_verified": True, "unauthorized_status": 403,
                    "authenticated_invalid_status": 400}
        def provenance(target, main):
            self.assertEqual((target, main), (TARGET, MAIN))
            calls.append("trial")
            return proof if proof is not None else {
                "target": TARGET, "module_sha256": INITIAL_DIGEST,
                "deployment_id": IDS[2], "trial_verified": True}
        def request(path):
            self.assertEqual(path, "branches/main")
            calls.append("main")
            return {"commit": {"sha": next(branches)}}
        def inventory(read, target):
            self.assertEqual(target, TARGET)
            calls.append("inventory")
        def read(path):
            self.assertEqual(path, DEPLOYMENTS + "?per_page=1")
            calls.append("deployment")
            return {"result": {"deployments": [{"id": next(deployments),
                    "versions": [{"version_id": TARGET, "percentage": 100}]}]}}
        def verify(read, target, secret, *, digest):
            self.assertEqual((target, digest), (TARGET, INITIAL_DIGEST))
            calls.append("probe")
            return expected if evidence is None else expected | evidence
        result = verify_registration_worker(read, TARGET, MAIN, "synthetic",
            request=request, provenance=provenance, inventory=inventory, verify=verify)
        return result, expected, calls

    def test_registration_bridge_checks_both_boundaries(self):
        result, expected, calls = self.bridge()
        self.assertEqual(result, expected)
        self.assertEqual(calls, ["trial", "main", "inventory", "deployment",
                                 "probe", "main", "inventory", "deployment"])

    def test_registration_bridge_rejects_replaced_deployment(self):
        for ids in ([IDS[1], IDS[2]], [IDS[2], IDS[1]]):
            with self.assertRaisesRegex(Refuse, "TRIAL_DEPLOYMENT_CHANGED"):
                self.bridge(deployment_ids=ids)

    def test_registration_bridge_rejects_moved_main(self):
        for mains in (["b" * 40, MAIN], [MAIN, "b" * 40]):
            with self.assertRaisesRegex(Refuse, "MAIN_MOVED"):
                self.bridge(mains=mains)

    def test_registration_bridge_rejects_bad_evidence(self):
        with self.assertRaisesRegex(Refuse, "TRIAL_EVIDENCE_REQUIRED"):
            self.bridge(proof={"trial_verified": False})
        for evidence in ({"enabled": 1}, {"module_sha256": "b" * 64},
                         {"namespace_verified": False}, {"extra": True},
                         {"authenticated_invalid_status": 200}):
            with self.assertRaisesRegex(Refuse, "WORKER_EVIDENCE_MISMATCH"):
                self.bridge(evidence=evidence)



if __name__ == "__main__":
    unittest.main()
