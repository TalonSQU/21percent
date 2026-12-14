import unittest
from datetime import timedelta
from maximus_deploy import Refuse, REPO
from maximus_activate import DEPLOYMENTS
from maximus_live_snapshot import ACCEPTED_VERSION
from maximus_stage_recovery import stamp
from maximus_migration_rollback_entry import (VERSION, WORKFLOW, ENVIRONMENT, CONFIRMATION, OWNER_TEST,
    ACTIVATE_SHA, ACTIVATE_RUN, ACTIVATE_WORKFLOW_ID, ACTIVATE_WORKFLOW, ACTIVATE_JOBS,
    ACTIVATION_WINDOW, ACTIVATION_DEPLOYMENT, CONTRACT_SHA, TARGET, admit, MigrationRollbackCloudflare)
from test_maximus_migration_activation_entry import setup as activation_fixture, RID, WID, ENV_ID
from test_maximus_migration_admission import owner_run_fixture, job, step, OWNER, HEAD

NOW = stamp(ACTIVATION_WINDOW[1]) + timedelta(seconds=301)


def setup():
    responses, commands, env = activation_fixture()
    path = "actions/runs/" + str(ACTIVATE_RUN)
    responses[path] = owner_run_fixture(ACTIVATE_RUN, ACTIVATE_SHA, ACTIVATE_WORKFLOW,
                                       ACTIVATE_WORKFLOW_ID, True) | {"run_number": 1}
    responses["actions/workflows/" + ACTIVATE_WORKFLOW] = {
        "id": ACTIVATE_WORKFLOW_ID, "state": "active", "path": ".github/workflows/" + ACTIVATE_WORKFLOW}
    responses["actions/workflows/" + str(ACTIVATE_WORKFLOW_ID) + "/runs"] = {
        "total_count": 1, "workflow_runs": [{"id": ACTIVATE_RUN}]}
    responses[path + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
        "environments": [{"id": ENV_ID, "name": ENVIRONMENT}]}]
    rows = [job(ACTIVATE_RUN, ACTIVATE_SHA, "rebuild", ACTIVATE_JOBS["rebuild"], [
        step("Verify exact owner admission before any cloud credentials", 0),
        step("Rebuild both exact modules and independently repeat candidate", 2),
        step("Transfer exact verified bytes only", 4)]),
        job(ACTIVATE_RUN, ACTIVATE_SHA, "activation", ACTIVATE_JOBS["activation"], [
        step("Download exact run artifact", 6),
        step("Verify recorded owner approval before cloud credentials", 8),
        step("Activate exact staged architecture once", 10)])]
    for i, item in enumerate([s for row in rows for s in row["steps"]][:-1]):
        item.update(started_at=f"2026-12-14T15:30:{i*2:02d}Z",
                    completed_at=f"2026-12-14T15:30:{i*2+1:02d}Z")
    rows[1]["steps"][-1].update(started_at=ACTIVATION_WINDOW[0], completed_at=ACTIVATION_WINDOW[1])
    responses[path + "/attempts/1/jobs"] = {"total_count": 2, "jobs": rows}
    commands[("rev-list", "--first-parent", HEAD)] = HEAD + "\n" + CONTRACT_SHA + "\n" + ACTIVATE_SHA + "\n" + commands[("rev-list", "--first-parent", HEAD)].split("\n", 1)[1]
    commands[("show", ACTIVATE_SHA + ":VERSION")] = "0.2.16"
    commands[("show", CONTRACT_SHA + ":VERSION")] = "0.2.17"
    responses["git/ref/tags/v0.2.16"] = {"object": {"type": "commit", "sha": ACTIVATE_SHA}}
    responses["git/ref/tags/v0.2.17"] = {"object": {"type": "commit", "sha": CONTRACT_SHA}}
    responses["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": HEAD}}
    path = "actions/runs/" + str(RID)
    responses[path] = owner_run_fixture(RID, HEAD, WORKFLOW, WID)
    responses["actions/workflows/" + WORKFLOW] = {"id": WID, "state": "active", "path": ".github/workflows/" + WORKFLOW}
    env.update(GITHUB_WORKFLOW_REF=REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
               MIGRATION_CONFIRMATION=CONFIRMATION, OWNER_TEST=OWNER_TEST)
    return responses, commands, env


class MigrationRollbackEntry(unittest.TestCase):
    def invoke(self, mutate=None, approved=True, now=NOW):
        r, c, e = setup()
        if mutate:
            mutate(r, c, e)
        return admit(e, approved=approved, request=lambda p, **kw: r[p], command=lambda *a: c[a],
                     version=VERSION, bridge=lambda sha: {"status": "MIGRATION_SOURCE_MATCH",
                        "target_sha": sha, "deployment_authorized": False}, ci=lambda *args: [1, 2, 3], now=now)

    def test_exact_origin_separate_approval_and_owner_test(self):
        self.assertTrue(self.invoke())
        path = "actions/runs/" + str(RID) + "/approvals"
        self.assertTrue(self.invoke(lambda r,c,e: r.update({path: []}), approved=False))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_APPROVAL_REQUIRED$"):
            self.invoke(lambda r,c,e: r.update({path: []}))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ROLLBACK_CONTEXT_REQUIRED$"):
            self.invoke(lambda r,c,e: e.update(OWNER_TEST=""))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ROLLBACK_PROPAGATION_WINDOW_REQUIRED$"):
            self.invoke(now=stamp(ACTIVATION_WINDOW[1]) + timedelta(seconds=299))

    def test_refuse_mutated_activation_and_current_run(self):
        # A broken baseline must never turn negative cases green.
        self.assertTrue(self.invoke())
        path = "actions/runs/" + str(ACTIVATE_RUN)
        for key, value in (("run_number", 2), ("run_attempt", 2), ("conclusion", "failure"), ("head_sha", HEAD)):
            with self.subTest(key=key), self.assertRaisesRegex(Refuse, "^MIGRATION_ROLLBACK_ACTIVATION_RUN_REQUIRED$"):
                self.invoke(lambda r,c,e: r[path].update({key: value}))
        for key, value, reason in (
                ("conclusion", "failure", "MIGRATION_ORIGIN_STEP_REQUIRED"),
                ("started_at", "2026-12-14T15:34:26Z", "MIGRATION_ROLLBACK_ACTIVATION_TIME_REQUIRED")):
            with self.subTest(key=key), self.assertRaisesRegex(Refuse, "^" + reason + "$"):
                self.invoke(lambda r,c,e: r[path + "/attempts/1/jobs"]["jobs"][1]["steps"][2].update({key: value}))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_APPROVAL_REQUIRED$"):
            self.invoke(lambda r,c,e: r.update({path + "/approvals": []}))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ROLLBACK_CONTEXT_REQUIRED$"):
            self.invoke(lambda r,c,e: e.update(GITHUB_RUN_NUMBER="2"))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ENVIRONMENT_REQUIRED$"):
            self.invoke(lambda r,c,e: r["environments/" + ENVIRONMENT].update(can_admins_bypass=True))

    def test_fixed_enabled_target_and_previous_deployment(self):
        cf = MigrationRollbackCloudflare("a" * 32, "fake")
        self.assertEqual(cf.target, ACCEPTED_VERSION)
        self.assertEqual(cf.previous_guard, {"expected_version": TARGET,
                                              "expected_deployment": ACTIVATION_DEPLOYMENT})
        with self.assertRaises(Refuse):
            cf.create_deployment(DEPLOYMENTS, {"strategy": "percentage",
                                 "versions": [{"version_id": TARGET, "percentage": 100}]})
        self.assertFalse(cf.write_attempted)


if __name__ == "__main__":
    unittest.main()
