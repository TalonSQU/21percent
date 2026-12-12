import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_activate import DEPLOYMENTS
from maximus_stage import INITIAL_DIGEST
from maximus_version_safety import INITIAL_VERSION
from maximus_recovered_provenance import RECOVERY_RECORD
from maximus_cutover_provenance import (
    TRIAL_SHA, TRIAL_PATH, TRIAL_WORKFLOW, ALL_STEPS, STEP_NAMES, TRIAL_VERSION,
    REACTIVATION_SOURCE_SHA, REACTIVATION_SOURCE_VERSION,
    ACTIVATION_RECOVERY_WORKFLOW, ACTIVATION_RECOVERY_PATH, ACTIVATION_RECOVERY_STEP,
    ROLLBACK_RECOVERY_WORKFLOW, ROLLBACK_RECOVERY_PATH, ROLLBACK_RECOVERY_STEP,
    ROLLBACK_RUN, ROLLBACK_JOB, verify_cutover_provenance, verify_trial_deployment)
from maximus_activation_recovery import ORIGIN_RUN, ORIGIN_JOB
from maximus_stage_recovery import stamp
from repository_maintenance import REPO

TARGET = RECOVERY_RECORD["target_id"]
MAIN = "a" * 40
IDS = [f"{i}2345678-1234-1234-1234-123456789abc" for i in (3, 4, 5)]
WINDOW = ("2026-12-12T18:35:00+00:00", "2026-12-12T18:35:30+00:00")


class Trial(unittest.TestCase):
    def fixtures(self):
        first = {"run_id": 100, "attempt": 1, "job_id": 200, "deployment_id": IDS[0],
                 "version_id": TARGET, "created_on": "2026-12-12T17:26:00Z",
                 "failed_run": ORIGIN_RUN, "failed_job": ORIGIN_JOB,
                 "status": "ACTIVE_READBACK_VERIFIED", "webhook_registered": False,
                 "write_acknowledgement_verified": False}
        disabled = {"run_id": 101, "attempt": 1, "job_id": 201, "deployment_id": IDS[1],
                    "version_id": INITIAL_VERSION, "staged_version": TARGET,
                    "module_sha256": INITIAL_DIGEST, "created_on": "2026-12-12T18:09:12Z",
                    "previous_deployment_id": IDS[0], "failed_run": ROLLBACK_RUN,
                    "failed_job": ROLLBACK_JOB, "status": "DISABLED_READBACK_VERIFIED",
                    "enabled": False, "webhook_registered": False,
                    "write_acknowledgement_verified": False, "disabled_probes_verified": True}
        active = {"run_id": 102, "attempt": 1, "job_id": 202, "deployment_id": IDS[2],
                  "version_id": TARGET}
        record = {"source_sha": REACTIVATION_SOURCE_SHA, "target_id": TARGET, "digest": INITIAL_DIGEST,
                  "recovery": first, "rollback_recovery": disabled, "reactivation": active}
        runs, jobs = {}, {}
        for i, wf, path, sha, name, step_name, start, end in (
            (100, ACTIVATION_RECOVERY_WORKFLOW, ACTIVATION_RECOVERY_PATH, TRIAL_SHA, "recovery",
             ACTIVATION_RECOVERY_STEP, "18:01:30", "18:01:50"),
            (101, ROLLBACK_RECOVERY_WORKFLOW, ROLLBACK_RECOVERY_PATH, REACTIVATION_SOURCE_SHA, "recovery",
             ROLLBACK_RECOVERY_STEP, "18:30:00", "18:30:30"),
            (102, TRIAL_WORKFLOW, TRIAL_PATH, REACTIVATION_SOURCE_SHA, "activation",
             STEP_NAMES["activate"], "18:35:00", "18:35:30")):
            runs[i] = {"id": i, "run_attempt": 1, "workflow_id": wf, "path": path,
                       "event": "workflow_dispatch", "head_branch": "main", "head_sha": sha,
                       "status": "completed", "conclusion": "success",
                       "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
            common = {"run_id": i, "run_attempt": 1, "head_sha": sha,
                      "status": "completed", "conclusion": "success"}
            names = ALL_STEPS if name == "activation" else (step_name,)
            steps = [{"name": s, "status": "completed",
                      "conclusion": "success" if s == step_name or (name == "activation" and s == ALL_STEPS[0]) else "skipped",
                      "started_at": "2026-12-12T"+start+"Z", "completed_at": "2026-12-12T"+end+"Z"} for s in names]
            jobs[i] = {"total_count": 2, "jobs": [common | {"name": "gate", "id": i+200},
                       common | {"name": name, "id": i+100, "steps": steps}]}
        def request(path, **kw):
            if path == "branches/main":
                return {"commit": {"sha": MAIN}}
            if path == "git/ref/tags/v" + TRIAL_VERSION:
                return {"object": {"type": "commit", "sha": TRIAL_SHA}}
            if path == "git/ref/tags/v" + REACTIVATION_SOURCE_VERSION:
                return {"object": {"type": "commit", "sha": REACTIVATION_SOURCE_SHA}}
            if path.startswith("actions/runs/"):
                parts = path.split("/")
                return runs[int(parts[2])] if len(parts) == 3 else jobs[int(parts[2])]
            self.fail("unexpected request " + path)
        def command(*args):
            if args == ("rev-parse", "HEAD"):
                return MAIN
            if args == ("rev-list", "--first-parent", MAIN):
                return MAIN + "\n" + REACTIVATION_SOURCE_SHA + "\n" + TRIAL_SHA
            if args == ("show", TRIAL_SHA + ":VERSION"):
                return TRIAL_VERSION
            if args == ("show", REACTIVATION_SOURCE_SHA + ":VERSION"):
                return REACTIVATION_SOURCE_VERSION
            self.fail("unexpected command")
        return record, runs, jobs, request, command

    def execute(self, record, request, command, *, proof=None, **options):
        arguments = {
            "pinned_recovery": record.get("recovery") if isinstance(record, dict) else None,
            "pinned_rollback": record.get("rollback_recovery") if isinstance(record, dict) else None,
            "pinned_reactivation": record.get("reactivation") if isinstance(record, dict) else None,
            "origin": lambda *a, **k: (stamp("2026-12-12T17:25:45Z"), stamp("2026-12-12T17:26:05Z")),
            "rollback_origin": lambda *a, **k: (stamp("2026-12-12T18:08:46Z"), stamp("2026-12-12T18:09:16Z")),
        } | options
        with patch("maximus_cutover_provenance.exact_pass", return_value=1) as ci:
            result = verify_cutover_provenance(TARGET, MAIN, record=record, request=request, command=command,
                provenance=proof or (lambda *a: {"target": TARGET, "module_sha256": INITIAL_DIGEST}), **arguments)
        self.assertEqual(ci.call_count, 6)
        return result

    def test_missing_or_substituted_pins_fail_closed(self):
        record, _, _, request, command = self.fixtures()
        with self.assertRaisesRegex(Refuse, "PINNED_ACTIVATION_RECOVERY_MISMATCH"):
            verify_cutover_provenance(TARGET, MAIN, record=record, request=request, command=command)
        with self.assertRaisesRegex(Refuse, "PINNED_ROLLBACK_RECOVERY_MISMATCH"):
            self.execute(record, request, command, pinned_rollback=None)
        with self.assertRaisesRegex(Refuse, "PINNED_REACTIVATION_MISMATCH"):
            self.execute(record, request, command, pinned_reactivation=None)
        with self.assertRaisesRegex(Refuse, "TRIAL_EVIDENCE_REQUIRED"):
            verify_cutover_provenance(TARGET, MAIN, record=None, request=request, command=command)

    def test_exact_mixed_trial_and_final_deployment(self):
        record, _, _, request, command = self.fixtures()
        self.assertEqual(self.execute(record, request, command), {
            "target": TARGET, "module_sha256": INITIAL_DIGEST,
            "deployment_id": IDS[2], "trial_verified": True, "deployment_window": WINDOW})

    def test_incomplete_or_wrong_source_refused(self):
        record, _, _, request, command = self.fixtures()
        for bad in (None, record | {"rollback_recovery": None},
                    record | {"digest": "b" * 64}, record | {"target_id": INITIAL_VERSION},
                    record | {"source_sha": TRIAL_SHA}):
            with self.assertRaises(Refuse):
                self.execute(bad, request, command)

    def test_reactivation_record_cannot_be_substituted(self):
        record, _, _, request, command = self.fixtures()
        pinned = dict(record["reactivation"])
        record["reactivation"]["deployment_id"] = IDS[1]
        with self.assertRaisesRegex(Refuse, "PINNED_REACTIVATION_MISMATCH"):
            self.execute(record, request, command, pinned_reactivation=pinned)

    def test_wrong_workflow_or_failed_reactivation_refused(self):
        for changes in ({"event": "pull_request"}, {"head_sha": TRIAL_SHA}, {"workflow_id": 1},
                        {"run_attempt": 2}, {"conclusion": "failure"}):
            record, runs, _, request, command = self.fixtures()
            runs[102].update(changes)
            with self.assertRaisesRegex(Refuse, "TRIAL_RUN_NOT_VERIFIED"):
                self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        step = next(s for s in jobs[102]["jobs"][1]["steps"] if s["name"] == STEP_NAMES["activate"])
        step["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "TRIAL_OPERATION_NOT_VERIFIED"):
            self.execute(record, request, command)

    def test_failed_rollback_cannot_be_substituted_for_recovery(self):
        for changes in ({"conclusion": "failure"}, {"head_sha": TRIAL_SHA},
                        {"workflow_id": TRIAL_WORKFLOW}, {"run_attempt": 2}):
            record, runs, _, request, command = self.fixtures()
            runs[101].update(changes)
            with self.assertRaisesRegex(Refuse, "ROLLBACK_RECOVERY_RUN_NOT_VERIFIED"):
                self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        jobs[101]["jobs"][1]["steps"][0]["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "ROLLBACK_RECOVERY_STEP_NOT_VERIFIED"):
            self.execute(record, request, command)

    def test_sequence_and_unique_deployments_required(self):
        record, _, jobs, request, command = self.fixtures()
        jobs[101]["jobs"][1]["steps"][0]["started_at"] = "2026-12-12T18:09:00Z"
        with self.assertRaisesRegex(Refuse, "ROLLBACK_RECOVERY_TIME_MISMATCH"):
            self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        step = next(s for s in jobs[102]["jobs"][1]["steps"] if s["name"] == STEP_NAMES["activate"])
        step["started_at"] = "2026-12-12T18:29:00Z"
        with self.assertRaisesRegex(Refuse, "TRIAL_SEQUENCE_MISMATCH"):
            self.execute(record, request, command)
        record, _, _, request, command = self.fixtures()
        record["reactivation"]["deployment_id"] = IDS[0]
        with self.assertRaisesRegex(Refuse, "TRIAL_SEQUENCE_MISMATCH"):
            self.execute(record, request, command)

    def test_recovered_activation_never_counts_as_successful_write(self):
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

    def test_disabled_recovery_requires_all_exact_evidence(self):
        for changes in ({"write_acknowledgement_verified": True}, {"webhook_registered": True},
                        {"enabled": True}, {"disabled_probes_verified": False},
                        {"previous_deployment_id": IDS[2]}, {"created_on": "2026-12-12T18:09:20Z"},
                        {"failed_job": 1}, {"version_id": TARGET}, {"deployment_id": IDS[0]}):
            record, _, _, request, command = self.fixtures()
            record["rollback_recovery"].update(changes)
            with self.assertRaises(Refuse):
                self.execute(record, request, command)

    def test_recovery_step_and_order_required(self):
        record, _, jobs, request, command = self.fixtures()
        jobs[100]["jobs"][1]["steps"][0]["conclusion"] = "skipped"
        with self.assertRaisesRegex(Refuse, "ACTIVATION_RECOVERY_STEP_NOT_VERIFIED"):
            self.execute(record, request, command)
        record, _, jobs, request, command = self.fixtures()
        jobs[100]["jobs"][1]["steps"][0]["completed_at"] = "2026-12-12T18:10:00Z"
        with self.assertRaisesRegex(Refuse, "ROLLBACK_RECOVERY_CREATION_MISMATCH"):
            self.execute(record, request, command)

    def test_staging_provenance_failure_refuses(self):
        record, _, _, request, command = self.fixtures()
        with self.assertRaisesRegex(Refuse, "TRIAL_STAGING_PROVENANCE_MISMATCH"):
            self.execute(record, request, command, proof=lambda *a: {"target": INITIAL_VERSION})

    def test_failed_rollback_origin_is_required(self):
        record, _, _, request, command = self.fixtures()
        def refused(*a, **k):
            raise Refuse("FAILED_ROLLBACK_TIME_MISMATCH")
        with self.assertRaisesRegex(Refuse, "FAILED_ROLLBACK_TIME_MISMATCH"):
            self.execute(record, request, command, rollback_origin=refused)

    def test_current_exact_deployment_is_required(self):
        current = {"id": IDS[2], "source": "api", "strategy": "percentage",
                   "created_on": "2026-12-12T18:35:12Z",
                   "versions": [{"version_id": TARGET, "percentage": 100}]}
        calls = []
        def read(path):
            calls.append(path)
            return {"result": {"deployments": [current]} if path.endswith("?per_page=1") else current}
        self.assertTrue(verify_trial_deployment(read, TARGET, IDS[2], window=WINDOW))
        self.assertEqual(calls, [DEPLOYMENTS+"?per_page=1", DEPLOYMENTS+"/"+IDS[2], DEPLOYMENTS+"?per_page=1"])

    def test_any_inconsistent_deployment_observation_refuses(self):
        current = {"id": IDS[2], "source": "api", "strategy": "percentage",
                   "created_on": "2026-12-12T18:35:12Z",
                   "versions": [{"version_id": TARGET, "percentage": 100}]}
        faults = (
            {"id": IDS[1]}, {"source": "other"}, {"strategy": "other"},
            {"created_on": "invalid"}, {"created_on": "2026-12-12T18:34:59Z"},
            {"created_on": "2026-12-12T18:35:31Z"}, {"versions": [{"version_id": INITIAL_VERSION, "percentage": 100}]},
            {"versions": [{"version_id": TARGET, "percentage": 90}]},
            {"versions": [{"version_id": TARGET, "percentage": "100"}]},
        )
        for fault in faults:
            for index in range(3):
                calls = []
                def read(path):
                    row = current | fault if len(calls) == index else current
                    calls.append(path)
                    return {"result": {"deployments": [row]} if path.endswith("?per_page=1") else row}
                with self.assertRaisesRegex(Refuse, "TRIAL_DEPLOYMENT_CHANGED"):
                    verify_trial_deployment(read, TARGET, IDS[2], window=WINDOW)
        for index in range(3):
            calls = []
            def read(path):
                row = current | {"created_on": "2026-12-12T18:35:13Z"} if len(calls) == index else current
                calls.append(path)
                return {"result": {"deployments": [row]} if path.endswith("?per_page=1") else row}
            with self.assertRaisesRegex(Refuse, "TRIAL_DEPLOYMENT_CHANGED"):
                verify_trial_deployment(read, TARGET, IDS[2], window=WINDOW)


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
                "deployment_id": IDS[2], "trial_verified": True, "deployment_window": WINDOW}
        def request(path):
            self.assertEqual(path, "branches/main")
            calls.append("main")
            return {"commit": {"sha": next(branches)}}
        def inventory(read, target):
            self.assertEqual(target, TARGET)
            calls.append("inventory")
        reads = 0
        current = None
        def read(path):
            nonlocal reads, current
            if reads % 3 == 0:
                current = {"id": next(deployments), "source": "api", "strategy": "percentage",
                           "created_on": "2026-12-12T18:35:12Z",
                           "versions": [{"version_id": TARGET, "percentage": 100}]}
            detail = reads % 3 == 1
            self.assertEqual(path, DEPLOYMENTS + "/" + IDS[2] if detail else DEPLOYMENTS + "?per_page=1")
            calls.append("deployment_detail" if detail else "deployment")
            reads += 1
            return {"result": current if detail else {"deployments": [current]}}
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
        self.assertEqual(calls, ["trial", "main", "inventory", "deployment", "deployment_detail", "deployment",
                                 "probe", "main", "inventory", "deployment", "deployment_detail", "deployment"])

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
