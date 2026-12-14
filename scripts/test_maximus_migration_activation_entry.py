import unittest
from unittest.mock import patch
from maximus_deploy import Refuse, REPO
from maximus_activate import VERSIONS, DEPLOYMENTS
from maximus_migration_activation_entry import (VERSION, WORKFLOW, ENVIRONMENT, CONFIRMATION,
    STAGE_SHA, STAGE_RUN, STAGE_JOBS, STAGE_WINDOW, TARGET, CONTRACT_SHA, FAILED_WORKFLOW,
    FAILED_RUN, verify_stage_origin, admit, activation_read_path, MigrationActivationCloudflare)
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT
from maximus_migration_admission import WORKFLOW as STAGE_WORKFLOW
from test_maximus_migration_admission import fixture, owner_run_fixture, job, step, OWNER, ENV, HEAD

RID, WID, ENV_ID = 101, 102, 103


def setup():
    responses, commands = fixture()
    path = "actions/runs/" + str(STAGE_RUN)
    responses[path] = owner_run_fixture(STAGE_RUN, STAGE_SHA, STAGE_WORKFLOW, FAILED_WORKFLOW, True)
    responses["actions/workflows/" + str(FAILED_WORKFLOW) + "/runs"] = {
        "total_count": 2, "workflow_runs": [{"id": FAILED_RUN}, {"id": STAGE_RUN}]}
    stage_env = "environments/maximus-migration-stage"
    responses[path + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
        "environments": [{"id": responses[stage_env]["id"], "name": "maximus-migration-stage"}]}]
    rows = [job(STAGE_RUN, STAGE_SHA, "rebuild", STAGE_JOBS["rebuild"], [
        step("Verify exact owner admission before any cloud credentials", 0),
        step("Rebuild both exact modules and independently repeat candidate", 2),
        step("Transfer exact verified bytes only", 4)]),
        job(STAGE_RUN, STAGE_SHA, "stage", STAGE_JOBS["stage"], [
        step("Download exact run artifact", 6),
        step("Verify recorded owner approval before cloud credentials", 8),
        step("Stage architecture migration once without switching traffic", 10) |
        {"started_at": STAGE_WINDOW[0], "completed_at": STAGE_WINDOW[1]}])]
    responses[path + "/attempts/1/jobs"] = {"total_count": 2, "jobs": rows}
    commands[("rev-list", "--first-parent", HEAD)] = HEAD + "\n" + CONTRACT_SHA + "\n" + STAGE_SHA + "\n" + commands[("rev-list", "--first-parent", HEAD)].split("\n", 1)[1]
    commands[("show", STAGE_SHA + ":VERSION")] = "0.2.14"
    commands[("show", CONTRACT_SHA + ":VERSION")] = "0.2.15"
    responses["git/ref/tags/v0.2.14"] = {"object": {"type": "commit", "sha": STAGE_SHA}}
    responses["git/ref/tags/v0.2.15"] = {"object": {"type": "commit", "sha": CONTRACT_SHA}}
    responses["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": HEAD}}
    path = "actions/runs/" + str(RID)
    responses[path] = owner_run_fixture(RID, HEAD, WORKFLOW, WID)
    responses["actions/workflows/" + WORKFLOW] = {"id": WID, "state": "active", "path": ".github/workflows/" + WORKFLOW}
    responses["actions/workflows/" + str(WID) + "/runs"] = {"total_count": 1, "workflow_runs": [{"id": RID}]}
    envpath = "environments/" + ENVIRONMENT
    responses[envpath] = responses[stage_env] | {"id": ENV_ID, "name": ENVIRONMENT}
    responses[envpath + "/deployment-branch-policies"] = responses[stage_env + "/deployment-branch-policies"]
    responses[path + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
        "environments": [{"id": ENV_ID, "name": ENVIRONMENT}]}]
    env = ENV | {"GITHUB_RUN_ID": str(RID), "GITHUB_RUN_NUMBER": "1",
        "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
        "MIGRATION_CONFIRMATION": CONFIRMATION}
    return responses, commands, env


class MigrationActivationEntry(unittest.TestCase):
    def invoke(self, mutate=None, approved=True):
        r, c, e = setup()
        if mutate:
            mutate(r, c, e)
        return admit(e, approved=approved, request=lambda p, **kw: r[p], command=lambda *a: c[a],
                     version=VERSION, bridge=lambda sha: {"status": "MIGRATION_SOURCE_MATCH",
                        "target_sha": sha, "deployment_authorized": False}, ci=lambda *args: [1, 2, 3])

    def test_exact_origins_and_separate_approval(self):
        self.assertTrue(self.invoke())
        path = "actions/runs/" + str(RID) + "/approvals"
        self.assertTrue(self.invoke(lambda r,c,e: r.update({path: []}), approved=False))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: r.update({path: []}))

    def test_refuse_mutated_stage_and_current_run(self):
        path = "actions/runs/" + str(STAGE_RUN)
        for key, value in (("run_number", 3), ("run_attempt", 2), ("conclusion", "failure"), ("head_sha", HEAD)):
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(lambda r,c,e: r[path].update({key: value}))
        for key, value in (("conclusion", "failure"), ("started_at", "2026-12-14T12:08:55Z")):
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(lambda r,c,e: r[path + "/attempts/1/jobs"]["jobs"][1]["steps"][2].update({key: value}))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: r.update({path + "/approvals": []}))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: e.update(GITHUB_RUN_NUMBER="2"))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c,e: r["environments/" + ENVIRONMENT].update(can_admins_bypass=True))

    def test_bounded_transport_and_fixed_previous(self):
        self.assertEqual(activation_read_path(VERSIONS + TARGET + "?include=modules"), VERSIONS + TARGET + "?include=modules")
        self.assertEqual(activation_read_path(DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT), DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT)
        for path in (VERSIONS + "other?include=modules", DEPLOYMENTS + "/bad", "scripts/other/settings"):
            with self.subTest(path=path), self.assertRaises(Refuse):
                activation_read_path(path)
        cf = MigrationActivationCloudflare("a" * 32, "fake")
        self.assertEqual(cf.target, TARGET)
        self.assertEqual(cf.previous_guard, {"expected_version": ACCEPTED_VERSION, "expected_deployment": ACCEPTED_DEPLOYMENT})
        with self.assertRaises(Refuse):
            cf.create_deployment(DEPLOYMENTS, {"strategy": "percentage", "versions": [{"version_id": ACCEPTED_VERSION, "percentage": 100}]})
        self.assertFalse(cf.write_attempted)


if __name__ == "__main__":
    unittest.main()
