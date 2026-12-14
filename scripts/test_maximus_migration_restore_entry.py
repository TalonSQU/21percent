import unittest
from datetime import timedelta
from maximus_deploy import Refuse, REPO
from maximus_activate import DEPLOYMENTS
from maximus_live_snapshot import ACCEPTED_VERSION
from maximus_stage_recovery import stamp
from maximus_migration_restore_entry import (VERSION, WORKFLOW, ENVIRONMENT, CONFIRMATION, OWNER_TEST,
    ROLLBACK_SHA, ROLLBACK_RUN, ROLLBACK_WORKFLOW_ID, ROLLBACK_WORKFLOW, ROLLBACK_JOBS,
    ROLLBACK_WINDOW, ROLLBACK_DEPLOYMENT, CONTRACT_SHA, TARGET, admit, MigrationRestoreCloudflare)
from test_maximus_migration_rollback_entry import setup as rollback_fixture, RID, WID, ENV_ID
from test_maximus_migration_admission import owner_run_fixture, job, step, OWNER, HEAD

NOW = stamp(ROLLBACK_WINDOW[1]) + timedelta(seconds=301)


def setup():
    responses, commands, env = rollback_fixture()
    path = "actions/runs/" + str(ROLLBACK_RUN)
    responses[path] = owner_run_fixture(ROLLBACK_RUN, ROLLBACK_SHA, ROLLBACK_WORKFLOW,
                                       ROLLBACK_WORKFLOW_ID, True) | {"run_number": 1}
    responses["actions/workflows/" + ROLLBACK_WORKFLOW] = {
        "id": ROLLBACK_WORKFLOW_ID, "state": "active", "path": ".github/workflows/" + ROLLBACK_WORKFLOW}
    responses["actions/workflows/" + str(ROLLBACK_WORKFLOW_ID) + "/runs"] = {
        "total_count": 1, "workflow_runs": [{"id": ROLLBACK_RUN}]}
    responses[path + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
        "environments": [{"id": ENV_ID, "name": ENVIRONMENT}]}]
    rows = [job(ROLLBACK_RUN, ROLLBACK_SHA, "rebuild", ROLLBACK_JOBS["rebuild"], [
        step("Verify exact owner admission before any cloud credentials", 0),
        step("Rebuild both exact modules and independently repeat candidate", 2),
        step("Transfer exact verified bytes only", 4)]),
        job(ROLLBACK_RUN, ROLLBACK_SHA, "rollback", ROLLBACK_JOBS["rollback"], [
        step("Download exact run artifact", 6),
        step("Verify recorded owner approval before cloud credentials", 8),
        step("Rollback to exact previous enabled architecture once", 10)])]
    for i, item in enumerate([s for row in rows for s in row["steps"]][:-1]):
        item.update(started_at=f"2026-12-14T16:42:{i*2:02d}Z",
                    completed_at=f"2026-12-14T16:42:{i*2+1:02d}Z")
    rows[1]["steps"][-1].update(started_at=ROLLBACK_WINDOW[0], completed_at=ROLLBACK_WINDOW[1])
    responses[path + "/attempts/1/jobs"] = {"total_count": 2, "jobs": rows}
    commands[("rev-list", "--first-parent", HEAD)] = HEAD + "\n" + CONTRACT_SHA + "\n" + ROLLBACK_SHA + "\n" + commands[("rev-list", "--first-parent", HEAD)].split("\n", 1)[1]
    commands[("show", ROLLBACK_SHA + ":VERSION")] = "0.2.18"
    commands[("show", CONTRACT_SHA + ":VERSION")] = "0.2.19"
    responses["git/ref/tags/v0.2.18"] = {"object": {"type": "commit", "sha": ROLLBACK_SHA}}
    responses["git/ref/tags/v0.2.19"] = {"object": {"type": "commit", "sha": CONTRACT_SHA}}
    responses["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": HEAD}}
    path = "actions/runs/" + str(RID)
    responses[path] = owner_run_fixture(RID, HEAD, WORKFLOW, WID)
    responses["actions/workflows/" + WORKFLOW] = {"id": WID, "state": "active", "path": ".github/workflows/" + WORKFLOW}
    env.update(GITHUB_WORKFLOW_REF=REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
               MIGRATION_CONFIRMATION=CONFIRMATION, OWNER_TEST=OWNER_TEST)
    return responses, commands, env


class MigrationRestoreEntry(unittest.TestCase):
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
        with self.assertRaisesRegex(Refuse, "^MIGRATION_RESTORE_CONTEXT_REQUIRED$"):
            self.invoke(lambda r,c,e: e.update(OWNER_TEST=""))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_RESTORE_PROPAGATION_WINDOW_REQUIRED$"):
            self.invoke(now=stamp(ROLLBACK_WINDOW[1]) + timedelta(seconds=299))

    def test_refuse_mutated_rollback_and_current_run(self):
        # A broken baseline must never turn negative cases green.
        self.assertTrue(self.invoke())
        path = "actions/runs/" + str(ROLLBACK_RUN)
        for key, value in (("run_number", 2), ("run_attempt", 2), ("conclusion", "failure"), ("head_sha", HEAD)):
            with self.subTest(key=key), self.assertRaisesRegex(Refuse, "^MIGRATION_RESTORE_ROLLBACK_RUN_REQUIRED$"):
                self.invoke(lambda r,c,e: r[path].update({key: value}))
        for key, value, reason in (
                ("conclusion", "failure", "MIGRATION_ORIGIN_STEP_REQUIRED"),
                ("started_at", "2026-12-14T16:51:39Z", "MIGRATION_RESTORE_ROLLBACK_TIME_REQUIRED")):
            with self.subTest(key=key), self.assertRaisesRegex(Refuse, "^" + reason + "$"):
                self.invoke(lambda r,c,e: r[path + "/attempts/1/jobs"]["jobs"][1]["steps"][2].update({key: value}))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_APPROVAL_REQUIRED$"):
            self.invoke(lambda r,c,e: r.update({path + "/approvals": []}))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_RESTORE_CONTEXT_REQUIRED$"):
            self.invoke(lambda r,c,e: e.update(GITHUB_RUN_NUMBER="2"))
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ENVIRONMENT_REQUIRED$"):
            self.invoke(lambda r,c,e: r["environments/" + ENVIRONMENT].update(can_admins_bypass=True))

    def test_fixed_enabled_target_and_previous_deployment(self):
        cf = MigrationRestoreCloudflare("a" * 32, "fake")
        self.assertEqual(cf.target, TARGET)
        self.assertEqual(cf.previous_guard, {"expected_version": ACCEPTED_VERSION,
                                              "expected_deployment": ROLLBACK_DEPLOYMENT})
        with self.assertRaises(Refuse):
            cf.create_deployment(DEPLOYMENTS, {"strategy": "percentage",
                                 "versions": [{"version_id": ACCEPTED_VERSION, "percentage": 100}]})
        self.assertFalse(cf.write_attempted)


if __name__ == "__main__":
    unittest.main()
