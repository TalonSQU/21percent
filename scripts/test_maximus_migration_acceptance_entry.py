import unittest
from datetime import timedelta
from maximus_deploy import REPO, Refuse
from maximus_stage_recovery import stamp
from maximus_activate import DEPLOYMENTS
from maximus_migration_acceptance_entry import (
    VERSION, WORKFLOW, ENVIRONMENT, PRODUCTION_ENVIRONMENT, CONFIRMATION, OWNER_TEST,
    RESTORE_SHA, ACCEPTANCE_SHA, RESTORE_RUN, RESTORE_WORKFLOW_ID, RESTORE_WORKFLOW,
    RESTORE_JOBS, RESTORATION_WINDOW, RESTORATION_DEPLOYMENT, admit, acceptance_read_path)
from test_maximus_migration_restore_entry import setup as restore_fixture, RID, WID, ENV_ID
from test_maximus_migration_admission import owner_run_fixture, job, step, OWNER, HEAD

NOW = stamp(RESTORATION_WINDOW[1]) + timedelta(seconds=301)


def setup():
    r, c, e = restore_fixture()
    p = "actions/runs/" + str(RESTORE_RUN)
    r[p] = owner_run_fixture(RESTORE_RUN, RESTORE_SHA, RESTORE_WORKFLOW,
                             RESTORE_WORKFLOW_ID, True) | {"run_number": 1}
    r["actions/workflows/" + RESTORE_WORKFLOW] = {
        "id": RESTORE_WORKFLOW_ID, "state": "active", "path": ".github/workflows/" + RESTORE_WORKFLOW}
    r["actions/workflows/" + str(RESTORE_WORKFLOW_ID) + "/runs"] = {
        "total_count": 1, "workflow_runs": [{"id": RESTORE_RUN}]}
    r[p + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
        "environments": [{"id": ENV_ID, "name": PRODUCTION_ENVIRONMENT}]}]
    rows = [job(RESTORE_RUN, RESTORE_SHA, "rebuild", RESTORE_JOBS["rebuild"], [
        step("Verify exact owner admission before any cloud credentials", 0),
        step("Rebuild both exact modules and independently repeat candidate", 2),
        step("Transfer exact verified bytes only", 4)]),
        job(RESTORE_RUN, RESTORE_SHA, "restore", RESTORE_JOBS["restore"], [
        step("Download exact run artifact", 6),
        step("Verify recorded owner approval before cloud credentials", 8),
        step("Restore exact staged architecture once after verified rollback", 10)])]
    for i, item in enumerate([s for row in rows for s in row["steps"]][:-1]):
        item.update(started_at=f"2026-12-14T17:44:{i*2:02d}Z",
                    completed_at=f"2026-12-14T17:44:{i*2+1:02d}Z")
    rows[1]["steps"][-1].update(started_at=RESTORATION_WINDOW[0],
                                completed_at=RESTORATION_WINDOW[1])
    r[p + "/attempts/1/jobs"] = {"total_count": 2, "jobs": rows}
    c[("rev-list", "--first-parent", HEAD)] = HEAD + "\n" + ACCEPTANCE_SHA + "\n" + RESTORE_SHA + "\n" + c[("rev-list", "--first-parent", HEAD)].split("\n", 1)[1]
    for v, sha in (("0.2.20", RESTORE_SHA), ("0.2.21", ACCEPTANCE_SHA)):
        c[("show", sha + ":VERSION")] = v
        r["git/ref/tags/v" + v] = {"object": {"type": "commit", "sha": sha}}
    r["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": HEAD}}
    p = "actions/runs/" + str(RID)
    r[p] = owner_run_fixture(RID, HEAD, WORKFLOW, WID)
    r["actions/workflows/" + WORKFLOW] = {"id": WID, "state": "active",
        "path": ".github/workflows/" + WORKFLOW}
    readonly_id = ENV_ID + 1
    r["environments/" + ENVIRONMENT] = {**r["environments/" + PRODUCTION_ENVIRONMENT],
                                       "id": readonly_id, "name": ENVIRONMENT}
    r["environments/" + ENVIRONMENT + "/deployment-branch-policies"] = r["environments/" + PRODUCTION_ENVIRONMENT + "/deployment-branch-policies"]
    r[p + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
                            "environments": [{"id": readonly_id, "name": ENVIRONMENT}]}]
    e.update(GITHUB_WORKFLOW_REF=REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
             MIGRATION_CONFIRMATION=CONFIRMATION, OWNER_TEST=OWNER_TEST,
             NETWORK_ATTESTATION="RF_NO_VPN_NOT_VERIFIED")
    return r, c, e


class MigrationAcceptanceEntry(unittest.TestCase):
    def invoke(self, mutate=None, approved=True, now=NOW):
        r, c, e = setup()
        if mutate:
            mutate(r, c, e)
        return admit(e, approved=approved, request=lambda p, **kw: r[p], command=lambda *a: c[a],
                     version=VERSION, bridge=lambda sha: {"status": "MIGRATION_SOURCE_MATCH",
                        "target_sha": sha, "deployment_authorized": False}, ci=lambda *args: [1, 2, 3], now=now)

    def test_exact_origin_and_explicit_attestations(self):
        self.assertTrue(self.invoke())
        self.assertTrue(self.invoke(lambda r,c,e: e.update(NETWORK_ATTESTATION="RF_NO_VPN_PASS")))
        for key in ("OWNER_TEST", "NETWORK_ATTESTATION"):
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(lambda r,c,e: e.update({key: ""}))
        with self.assertRaises(Refuse):
            self.invoke(now=stamp(RESTORATION_WINDOW[1]) + timedelta(seconds=299))

    def test_refuse_mutated_restoration_and_approval(self):
        self.assertTrue(self.invoke())
        p = "actions/runs/" + str(RESTORE_RUN)
        for key, value in (("run_number", 2), ("run_attempt", 2), ("conclusion", "failure"), ("head_sha", HEAD)):
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(lambda r,c,e: r[p].update({key: value}))
        for path in (p + "/approvals", "actions/runs/" + str(RID) + "/approvals"):
            with self.subTest(path=path), self.assertRaises(Refuse):
                self.invoke(lambda r,c,e: r.update({path: []}))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: r[p + "/attempts/1/jobs"]["jobs"][1]["steps"][-1].update(started_at="2026-12-14T19:37:29Z"))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: r["environments/" + ENVIRONMENT].update(can_admins_bypass=True))

    def test_readback_path_limits(self):
        self.assertEqual(acceptance_read_path(DEPLOYMENTS + "/" + RESTORATION_DEPLOYMENT),
                         DEPLOYMENTS + "/" + RESTORATION_DEPLOYMENT)
        with self.assertRaises(Refuse):
            acceptance_read_path(DEPLOYMENTS + "/eaf4b543-4b42-4b97-8ae9-2cc5044b84ef")
        with self.assertRaises(Refuse):
            acceptance_read_path("scripts/foreign/settings")


if __name__ == "__main__":
    unittest.main()
