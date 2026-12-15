import unittest
from maximus_deploy import Refuse
from maximus_event_u06_origin import verify_u06_origin, RELEASE_BASE, WORKFLOW, WORKFLOW_ID, VERSION, ENVIRONMENT, STEPS
from test_maximus_migration_acceptance_entry import setup, RID, OWNER
from test_maximus_migration_admission import owner_run_fixture, job, step

TARGET = "c" * 40
PATH = "actions/runs/" + str(RID)
JOBS = PATH + "/attempts/1/jobs"
HISTORY = "actions/workflows/" + str(WORKFLOW_ID) + "/runs"


def fixture():
    r, _, _ = setup()
    r["actions/workflows/" + WORKFLOW] = {"id": WORKFLOW_ID, "state": "active",
        "path": ".github/workflows/" + WORKFLOW}
    r[PATH] = owner_run_fixture(RID, RELEASE_BASE, WORKFLOW, WORKFLOW_ID, True) | {
        "run_number": 1, "created_at": "2026-12-16T08:00:00Z",
        "run_started_at": "2026-12-16T08:00:01Z", "updated_at": "2026-12-16T08:02:00Z"}
    r[HISTORY] = {"total_count": 1, "workflow_runs": [{"id": RID}]}
    r["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": RELEASE_BASE}}
    rows = []
    for i, name in enumerate(("rebuild", "readback")):
        steps = []
        for j, (_, title) in enumerate(item for item in STEPS if item[0] == name):
            s = i*20+j*3+2
            steps.append(step(title, s) | {"started_at": f"2026-12-16T08:00:{s:02d}Z",
                         "completed_at": f"2026-12-16T08:00:{s+1:02d}Z"})
        rows.append(job(RID, RELEASE_BASE, name, 501+i, steps))
    r[JOBS] = {"total_count": 2, "jobs": rows}
    c = {("rev-list", "--first-parent", TARGET): TARGET + "\n" + RELEASE_BASE,
         ("show", RELEASE_BASE + ":VERSION"): VERSION}
    return r, c


class EventU06OriginTests(unittest.TestCase):
    def invoke(self, mutate=None):
        r,c=fixture()
        if mutate:
            mutate(r,c)
        return verify_u06_origin(TARGET, RID, lambda p, **kw: r[p], lambda *a: c[a])

    def test_exact_completed_origin(self):
        result=self.invoke()
        self.assertEqual(result["status"], "EVENT_U06_ORIGIN_VERIFIED")
        self.assertEqual(result["readback_job_id"], 502)
        self.assertTrue(result["historical_workflow_verified"])
        for flag in ("current_provider_state_verified", "real_delivery_independently_verified",
                     "deployment_authorized"):
            self.assertIs(result[flag], False)

    def test_wrong_run_or_history_refused(self):
        for key,value in (("run_attempt",2),("run_number",2),("conclusion","failure"),
                          ("head_sha",TARGET),("actor",{"id":999,"login":"other"}),
                          ("workflow_id",1),("created_at","2026-12-13T00:00:00Z")):
            with self.subTest(key=key),self.assertRaises(Refuse):
                self.invoke(lambda r,c:r[PATH].update({key:value}))
        with self.assertRaises(Refuse):
            self.invoke(lambda r,c:r[HISTORY].update(total_count=2))

    def test_wrong_tag_lineage_approval_or_step_refused(self):
        for mutate in (
            lambda r,c:r["git/ref/tags/v"+VERSION]["object"].update(sha=TARGET),
            lambda r,c:c.update({("rev-list","--first-parent",TARGET):TARGET}),
            lambda r,c:r.update({PATH+"/approvals":[]}),
            lambda r,c:r["environments/"+ENVIRONMENT].update(can_admins_bypass=True),
            lambda r,c:r[JOBS]["jobs"][1]["steps"][-1].update(conclusion="skipped"),
            lambda r,c:r[JOBS]["jobs"][1]["steps"][-1].update(started_at="2026-12-16T07:59:59Z"),
            lambda r,c:r[JOBS]["jobs"][1].update(head_sha=TARGET),
        ):
            with self.subTest(mutate=mutate),self.assertRaises(Refuse):
                self.invoke(mutate)

    def test_second_boundary_refuses_changed_origin(self):
        r,c=fixture()
        calls=0
        def request(p,**kw):
            nonlocal calls
            if p==PATH:
                calls+=1
                if calls==2:
                    return r[p] | {"conclusion":"failure"}
            return r[p]
        with self.assertRaises(Refuse):
            verify_u06_origin(TARGET,RID,request,lambda *a:c[a])
