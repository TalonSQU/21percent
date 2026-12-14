import unittest
from copy import deepcopy
from maximus_deploy import REPO, Refuse
from maximus_migration_admission import (VERSION, WORKFLOW, ENVIRONMENT, CONFIRMATION,
    FAILED_SHA, FAILED_RUN, FAILED_WORKFLOW, FAILED_JOBS, verify_prewrite_refusal,
    SNAPSHOT_SHA, SNAPSHOT_RUN, SNAPSHOT_WORKFLOW, SNAPSHOT_JOBS, TRANSITION_SHA,
    TRANSITION_RUN, TRANSITION_JOB, admit, verify_approval)
from test_maximus_snapshot_entry import OWNER

HEAD = "a" * 40
RID = 71
WID = FAILED_WORKFLOW
ENV_ID = 91
ENV = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main",
       "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": HEAD, "GITHUB_WORKFLOW_SHA": HEAD,
       "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
       "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_NUMBER": "2", "GITHUB_RUN_ID": str(RID),
       "EXPECTED_SHA": HEAD, "MIGRATION_CONFIRMATION": CONFIRMATION}


def owner_run_fixture(run, sha, wf, wid, done=False):
    return {"id": run, "workflow_id": wid, "head_sha": sha, "head_branch": "main",
            "event": "workflow_dispatch", "path": ".github/workflows/" + wf, "run_attempt": 1,
            "run_number": 2 if done else 1, "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO}, "actor": OWNER.copy(),
            "triggering_actor": OWNER.copy(), "status": "completed" if done else "in_progress",
            "conclusion": "success" if done else None}


def step(name, seconds):
    return {"name": name, "status": "completed", "conclusion": "success",
            "started_at": "2026-12-14T09:00:%02dZ" % seconds,
            "completed_at": "2026-12-14T09:00:%02dZ" % (seconds+1)}


def job(run, sha, name, ident, steps):
    return {"id": ident, "run_id": run, "run_attempt": 1, "head_sha": sha, "name": name,
            "status": "completed", "conclusion": "success", "steps": steps}


def fixture():
    path = "environments/" + ENVIRONMENT
    stage_run = "actions/runs/" + str(RID)
    snapshot = "actions/runs/" + str(SNAPSHOT_RUN)
    transition = "actions/runs/" + str(TRANSITION_RUN)
    rows = [job(SNAPSHOT_RUN, SNAPSHOT_SHA, "rebuild", SNAPSHOT_JOBS["rebuild"],
                [step("Rebuild exact accepted historical module in isolated worktree", 0),
                 step("Transfer only verified accepted bytes", 2)]),
            job(SNAPSHOT_RUN, SNAPSHOT_SHA, "readback", SNAPSHOT_JOBS["readback"],
                [step("Recheck trusted source and protected environment without cloud credentials", 4),
                 step("Read accepted enabled Worker and Telegram configuration without writes", 6)])]
    runtime = owner_run_fixture(TRANSITION_RUN, TRANSITION_SHA, "maximus-runtime.yml", 450415436, True)
    runtime.update(event="push", conclusion="success")
    responses = {"": {"owner": OWNER.copy()}, "branches/main": {"commit": {"sha": HEAD}},
        "actions/workflows/" + WORKFLOW: {"id": WID, "state": "active", "path": ".github/workflows/" + WORKFLOW},
        stage_run: owner_run_fixture(RID, HEAD, WORKFLOW, WID) | {"run_number": 2},
        "actions/workflows/" + str(WID) + "/runs": {"total_count": 2, "workflow_runs": [{"id": RID}, {"id": FAILED_RUN}]},
        path: {"id": ENV_ID, "name": ENVIRONMENT, "can_admins_bypass": False,
               "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
               "protection_rules": [{"type": "required_reviewers", "prevent_self_review": False,
                                     "reviewers": [{"type": "User", "reviewer": OWNER.copy()}]},
                                    {"type": "branch_policy"}]},
        path + "/deployment-branch-policies": {"total_count": 1, "branch_policies": [{"name": "main", "type": "branch"}]},
        stage_run + "/approvals": [{"state": "approved", "user": OWNER.copy(),
                                    "environments": [{"id": ENV_ID, "name": ENVIRONMENT}]}],
        snapshot: owner_run_fixture(SNAPSHOT_RUN, SNAPSHOT_SHA, SNAPSHOT_WORKFLOW, 453126204, True),
        "actions/workflows/" + SNAPSHOT_WORKFLOW: {"id": 453126204, "path": ".github/workflows/" + SNAPSHOT_WORKFLOW},
        snapshot + "/attempts/1/jobs": {"total_count": 2, "jobs": rows},
        transition: runtime,
        transition + "/attempts/1/jobs": {"total_count": 1, "jobs": [
            job(TRANSITION_RUN, TRANSITION_SHA, "runtime", TRANSITION_JOB,
                [step("Rebuild accepted source and repeat exact migration candidate without cloud access", 8)])]},
        "git/ref/tags/v0.2.13": {"object": {"type": "commit", "sha": FAILED_SHA}},
        "git/ref/tags/v" + VERSION: {"object": {"type": "commit", "sha": HEAD}},
        "git/ref/tags/v0.2.10": {"object": {"type": "commit", "sha": SNAPSHOT_SHA}},
        "git/ref/tags/v0.2.11": {"object": {"type": "commit", "sha": TRANSITION_SHA}}}
    failed = "actions/runs/" + str(FAILED_RUN)
    responses[failed] = owner_run_fixture(FAILED_RUN, FAILED_SHA, WORKFLOW, WID, True) | {"run_number": 1, "conclusion": "failure"}
    names = [("Set up job", "success"),
        ("Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "success"),
        ("Verify exact owner admission before any cloud credentials", "failure"),
        ("Run actions/setup-node@2028fbc5c25fe9cf00d9f06a71cc4710d4507903", "skipped"),
        ("Rebuild both exact modules and independently repeat candidate", "skipped"),
        ("Transfer exact verified bytes only", "skipped"),
        ("Post Run actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "success"),
        ("Complete job", "success")]
    responses[failed + "/attempts/1/jobs"] = {"total_count": 2, "jobs": [
        job(FAILED_RUN, FAILED_SHA, "rebuild", FAILED_JOBS["rebuild"],
            [step(name, i*2) | {"conclusion": outcome} for i, (name, outcome) in enumerate(names)]) | {"conclusion": "failure"},
        job(FAILED_RUN, FAILED_SHA, "stage", FAILED_JOBS["stage"], []) | {"conclusion": "skipped"}]}
    commands = {("rev-parse", "HEAD"): HEAD, ("rev-list", "--first-parent", HEAD):
                "\n".join((HEAD, FAILED_SHA, TRANSITION_SHA, SNAPSHOT_SHA)),
                ("show", SNAPSHOT_SHA + ":VERSION"): "0.2.10",
                ("show", TRANSITION_SHA + ":VERSION"): "0.2.11"}
    return responses, commands


class MigrationAdmission(unittest.TestCase):
    def invoke(self, *, approved=True, env=ENV, mutate=None,
               bridge=lambda sha: {"status": "MIGRATION_SOURCE_MATCH", "target_sha": sha,
                                   "deployment_authorized": False}, ci=lambda *args: [1, 2, 3]):
        responses, commands = fixture()
        if mutate:
            mutate(responses, commands)
        return admit(env, approved=approved, request=lambda p, **kw: responses[p],
                     command=lambda *a: commands[a], version=VERSION, bridge=bridge, ci=ci)

    def test_build_gate_and_recorded_review(self):
        self.assertTrue(self.invoke(approved=False))
        self.assertTrue(self.invoke())
        path = "actions/runs/" + str(RID) + "/approvals"
        self.assertTrue(self.invoke(approved=False, mutate=lambda r,c: r.update({path: []})))
        for key in ENV:
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(env=ENV | {key: ""})

    def test_refuse_missing_or_wrong_approval(self):
        path = "actions/runs/" + str(RID) + "/approvals"
        for change in ([], [{"state": "rejected"}], [{"state": "approved", "user": OWNER,
                     "environments": [{"id": ENV_ID+1, "name": ENVIRONMENT}]}]):
            with self.subTest(change=change), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r,c: r.update({path: change}))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r,c: r[path][0].update(user={"id": 999, "login": OWNER["login"]}))

    def test_refuse_environment_history_ci_and_bridge(self):
        for path, key, wrong in (
            ("environments/" + ENVIRONMENT, "can_admins_bypass", True),
            ("environments/" + ENVIRONMENT, "protection_rules", []),
            ("environments/" + ENVIRONMENT + "/deployment-branch-policies", "branch_policies", [{"name": "*", "type": "branch"}]),
            ("actions/workflows/" + str(WID) + "/runs", "total_count", 3),
            ("branches/main", "commit", {"sha": "b"*40}),
            ("git/ref/tags/v" + VERSION, "object", {"type": "commit", "sha": "b"*40})):
            with self.subTest(path=path, key=key), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r,c: r[path].update({key: wrong}))
        with self.assertRaises(Refuse):
            self.invoke(bridge=lambda sha: {"status": "MIGRATION_SOURCE_MATCH", "target_sha": "b"*40})
        with self.assertRaises(Refuse):
            self.invoke(ci=lambda *args: [1, 2, True])

    def test_refuse_prewrite_evidence_changes(self):
        failed = "actions/runs/" + str(FAILED_RUN)
        jobs = failed + "/attempts/1/jobs"
        for key, value in (("run_attempt", 2), ("conclusion", "success"), ("head_sha", HEAD),
                           ("run_number", 2), ("workflow_id", 99)):
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r,c: r[failed].update({key: value}))
        for index, key, value in ((1, "conclusion", "failure"), (1, "steps", None),
                                  (0, "run_attempt", 2), (0, "id", 1)):
            with self.subTest(index=index, key=key), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r,c: r[jobs]["jobs"][index].update({key: value}))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r,c: r[jobs]["jobs"][0]["steps"][2].update(conclusion="success"))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r,c: r[jobs]["jobs"][0]["steps"][4].update(conclusion="success"))
        with self.assertRaises(Refuse):
            self.invoke(env=ENV | {"GITHUB_RUN_NUMBER": "3"})

    def test_refuse_wrong_historical_sha_jobs_or_chronology(self):
        snap = "actions/runs/" + str(SNAPSHOT_RUN)
        trans = "actions/runs/" + str(TRANSITION_RUN)
        for path, key, wrong in (
            (snap, "head_sha", HEAD), (snap, "run_attempt", 2), (snap, "conclusion", "failure"),
            (snap + "/attempts/1/jobs", "total_count", 1),
            (trans, "event", "pull_request"), (trans + "/attempts/1/jobs", "jobs", [])):
            with self.subTest(path=path, key=key), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r,c: r[path].update({key: wrong}))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r,c: r[snap + "/attempts/1/jobs"]["jobs"][1]["steps"][1].update(
                started_at="2026-12-14T08:00:00Z"))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r,c: c.update({("rev-list", "--first-parent", HEAD): HEAD}))


if __name__ == "__main__":
    unittest.main()
