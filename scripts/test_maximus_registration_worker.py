import unittest
from maximus_deploy import Refuse
from maximus_registration_worker import WORKFLOW, WORKFLOW_NAME, CONFIRMATION, check_registration_context, registration_admission, refusal_category
from maximus_recovered_provenance import RECOVERY_RECORD
from maximus_stage import INITIAL_DIGEST
from repository_maintenance import REPO

SHA = "a" * 40
TARGET = RECOVERY_RECORD["target_id"]
ENV = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main",
       "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": SHA, "GITHUB_WORKFLOW_SHA": SHA,
       "GITHUB_WORKFLOW_REF": REPO + "/" + WORKFLOW + "@refs/heads/main",
       "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_NUMBER": "1", "GITHUB_RUN_ID": "123", "CUTOVER_CONFIRMATION": CONFIRMATION}


class RegistrationAdmission(unittest.TestCase):
    def fixtures(self):
        workflow = {"id": 456, "path": WORKFLOW, "state": "active"}
        history = {"total_count": 1, "workflow_runs": [{"id": 123, "run_number": 1}]}
        run = {"id": 123, "workflow_id": 456, "run_attempt": 1, "run_number": 1, "path": WORKFLOW,
               "event": "workflow_dispatch", "head_branch": "main", "head_sha": SHA,
               "status": "in_progress", "conclusion": None,
               "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}}
        def request(path, **kw):
            return {"actions/workflows/" + WORKFLOW_NAME: workflow,
                    "actions/workflows/456/runs": history, "actions/runs/123": run}[path]
        return workflow, history, run, request

    def test_exact_first_run(self):
        _, _, _, request = self.fixtures()
        self.assertTrue(check_registration_context(ENV, SHA, TARGET, request=request))

    def test_untrusted_context_does_not_read_network(self):
        def request(*args, **kw):
            self.fail("unexpected request")
        for patch in ({"GITHUB_RUN_ATTEMPT": "2"}, {"GITHUB_RUN_NUMBER": "2"}, {"GITHUB_RUN_NUMBER": ""}, {"GITHUB_WORKFLOW_SHA": "b"*40},
                      {"GITHUB_WORKFLOW_REF": "other"}, {"CUTOVER_CONFIRMATION": ""},
                      {"GITHUB_RUN_ID": "0"}):
            with self.assertRaises(Refuse):
                check_registration_context(ENV | patch, SHA, TARGET, request=request)

    def test_prior_dispatch_or_missing_history_refuses(self):
        for value in ({"total_count": 2, "workflow_runs": [{"id": 123}, {"id": 122}]},
                      {"total_count": 0, "workflow_runs": []},
                      {"total_count": 1, "workflow_runs": [{"id": 122}]},
                      {"total_count": 1, "workflow_runs": [{"id": 123, "run_number": 2}]},
                      {"total_count": 1, "workflow_runs": [{"id": 123, "run_number": True}]}):
            _, history, _, request = self.fixtures()
            history.update(value)
            with self.assertRaisesRegex(Refuse, "REGISTRATION_HISTORY_REQUIRES_REVIEW"):
                check_registration_context(ENV, SHA, TARGET, request=request)

    def test_workflow_or_run_mismatch_refuses(self):
        workflow, _, _, request = self.fixtures()
        workflow["state"] = "disabled_manually"
        with self.assertRaises(Refuse):
            check_registration_context(ENV, SHA, TARGET, request=request)
        for patch in ({"run_attempt": 2}, {"run_number": 2}, {"run_number": True}, {"head_sha": "b"*40}, {"status": "completed"},
                      {"head_repository": {"full_name": "other/repo"}}):
            _, _, run, request = self.fixtures()
            run.update(patch)
            with self.assertRaisesRegex(Refuse, "REGISTRATION_RUN_NOT_VERIFIED"):
                check_registration_context(ENV, SHA, TARGET, request=request)

    def test_gate_requires_exact_trial_without_cloud_credentials(self):
        _, _, _, request = self.fixtures()
        env = ENV | {"EXPECTED_SHA": SHA, "TARGET_VERSION": TARGET}
        calls = []
        def context(expected, environment, local, version, **kw):
            self.assertEqual((expected, local), (SHA, SHA))
            self.assertNotIn("MAXIMUS_BOT_TOKEN", environment)
            self.assertNotIn("CLOUDFLARE_API_TOKEN", environment)
            calls.append("context")
        def provenance(target, expected):
            self.assertEqual((target, expected), (TARGET, SHA))
            calls.append("trial")
            return {"trial_verified": True, "target": TARGET, "module_sha256": INITIAL_DIGEST}
        self.assertTrue(registration_admission(env, request=request, command=lambda *a: SHA,
                                               context=context, provenance=provenance))
        self.assertEqual(calls, ["context", "trial"])

    def test_gate_rejects_missing_or_incorrect_trial(self):
        _, _, _, request = self.fixtures()
        env = ENV | {"EXPECTED_SHA": SHA, "TARGET_VERSION": TARGET}
        for proof in (None, {}, {"trial_verified": True, "target": TARGET,
                                "module_sha256": "wrong"}):
            with self.assertRaisesRegex(Refuse, "REGISTRATION_TRIAL_REQUIRED"):
                registration_admission(env, request=request, command=lambda *a: SHA,
                                       context=lambda *a, **k: None,
                                       provenance=lambda *a: proof)

    def test_gate_preserves_provenance_refusal(self):
        _, _, _, request = self.fixtures()
        def missing(*a):
            raise Refuse("TRIAL_EVIDENCE_REQUIRED")
        with self.assertRaisesRegex(Refuse, "TRIAL_EVIDENCE_REQUIRED"):
            registration_admission(ENV | {"EXPECTED_SHA": SHA, "TARGET_VERSION": TARGET},
                                   request=request, command=lambda *a: SHA,
                                   context=lambda *a, **k: None, provenance=missing)

    def test_refusal_categories_are_fixed_and_never_echo_exception_content(self):
        for reason, category in (("MAIN_MOVED", "SOURCE"),
                                 ("REGISTRATION_HISTORY_REQUIRES_REVIEW", "HISTORY"),
                                 ("PINNED_ROLLBACK_RECOVERY_MISMATCH", "TRIAL"),
                                 ("TRIAL_DEPLOYMENT_CHANGED", "DEPLOYMENT"),
                                 ("ENABLED_PROBE_FAILED", "WORKER"),
                                 ("TRUSTED_REGISTRATION_WORKFLOW_REQUIRED", "CONTEXT")):
            self.assertEqual(refusal_category(Refuse(reason)), category)
            self.assertEqual(refusal_category(RuntimeError(reason)), "UNKNOWN")
            self.assertEqual(refusal_category(Refuse(reason + " synthetic-secret")), "UNKNOWN")
        self.assertEqual(refusal_category(Refuse("synthetic-secret")), "UNKNOWN")
        self.assertEqual(refusal_category(Refuse({"reason": "MAIN_MOVED"})), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
