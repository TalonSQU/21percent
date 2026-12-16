import unittest
from copy import deepcopy
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_event_admission import PROFILES
from maximus_event_switch_entry import successful_origin, switch_admission, EventSwitchCloudflare
from maximus_event_stage import RESTORED_VERSION, RESTORATION_DEPLOYMENT
from maximus_activate import VERSIONS, DEPLOYMENTS
from test_maximus_migration_admission import fixture, owner_run_fixture, job, step, OWNER
from test_maximus_event_stage import NEW

HEAD = "a"*40
RID = 71
WID = 123456
STAGE = ("2026-12-16T13:10:00Z", "2026-12-16T13:11:00Z")
ACTIVE = ("2026-12-16T13:12:00Z", "2026-12-16T13:13:00Z")
DEPLOYMENT = "62345678-1234-1234-1234-123456789abc"


class SwitchEntryTests(unittest.TestCase):
    def origin_fixture(self, mode):
        r, _ = fixture()
        workflow, environment, _ = PROFILES[mode]
        name = "stage" if mode == "stage" else "activation"
        last = ("Stage exact content version once without switching traffic" if mode == "stage"
                else "Activate exact staged content once")
        r["actions/workflows/" + workflow] = {
            "id": WID, "state": "active", "path": ".github/workflows/" + workflow}
        path = "actions/runs/" + str(RID)
        r[path] = owner_run_fixture(RID, HEAD, workflow, WID, True) | {"run_number": 1}
        r["actions/workflows/" + str(WID) + "/runs"] = {
            "total_count": 1, "workflow_runs": [{"id": RID}]}
        r[path + "/attempts/1/jobs"] = {"total_count": 2, "jobs": [
            job(RID, HEAD, "rebuild", 101, [step(s, i*2) for i, s in enumerate((
                "Verify exact event admission before any cloud credentials",
                "Rebuild restored and current modules and independently repeat current",
                "Transfer exact event module pair"))]),
            job(RID, HEAD, name, 102, [step(s, 6+i*2) for i, s in enumerate((
                "Download exact run artifact", "Verify recorded owner approval before cloud credentials",
                last))])]}
        prior = next(k for k in r if k.startswith("environments/") and "/" not in k[13:])
        new = "environments/" + environment
        r[new] = deepcopy(r[prior]) | {"name": environment}
        r[new + "/deployment-branch-policies"] = deepcopy(r[prior + "/deployment-branch-policies"])
        r[path + "/approvals"] = [{"state": "approved", "user": OWNER.copy(),
            "environments": [{"id": r[new]["id"], "name": environment}]}]
        return r, path

    def test_origin_requires_exact_owner_run_jobs_and_approval(self):
        for mode in ("stage", "activate"):
            r, path = self.origin_fixture(mode)
            def invoke():
                return successful_origin(HEAD, RID, mode, OWNER, lambda p, **kw: r[p])
            self.assertEqual(invoke(), ("2026-12-14T09:00:10Z", "2026-12-14T09:00:11Z"))
            for key, value in (("run_attempt", 2), ("head_sha", "b"*40), ("conclusion", "failure")):
                old = r[path][key]
                r[path][key] = value
                with self.assertRaises(Refuse):
                    invoke()
                r[path][key] = old
            r[path + "/approvals"] = []
            with self.assertRaises(Refuse):
                invoke()

    def test_switch_admission_and_changed_origin(self):
        env = {"EXPECTED_SHA": HEAD, "TARGET_VERSION": NEW, "STAGE_RUN_ID": "71",
               "ACTIVATION_RUN_ID": "72", "ACTIVATION_DEPLOYMENT_ID": DEPLOYMENT}
        windows = {"stage": STAGE, "activate": ACTIVE}
        def origin(sha, rid, mode, owner, request):
            self.assertEqual(rid, 71 if mode == "stage" else 72)
            return windows[mode]
        def gate(env, **kwargs):
            self.assertTrue(kwargs["approved"])
            return lambda: True
        for mode in ("activate", "rollback"):
            result = switch_admission(env, mode, approved=True, gate=gate, origin=origin,
                                      request=lambda _: {"owner": OWNER})
            self.assertEqual(result[2], NEW)
            self.assertTrue(result[1]())
            windows["stage"] = ("2026-12-16T13:10:01Z", STAGE[1])
            with self.assertRaises(Refuse):
                result[1]()
            windows["stage"] = STAGE
        with self.assertRaises(Refuse):
            switch_admission(env | {"TARGET_VERSION": RESTORED_VERSION}, "activate",
                             gate=gate, origin=origin, request=lambda _: {"owner": OWNER})

    def test_transport_read_allowlist_and_previous_guard(self):
        cf = EventSwitchCloudflare("a"*32, "fixture", NEW, RESTORED_VERSION,
                                   RESTORATION_DEPLOYMENT, NEW)
        self.assertEqual(cf.previous_guard, {"expected_version": RESTORED_VERSION,
                                           "expected_deployment": RESTORATION_DEPLOYMENT})
        with patch("maximus_activation_transport.Cloudflare.read", return_value={"result": {}}) as read:
            self.assertEqual(cf.read(VERSIONS + NEW + "?include=modules"), {"result": {}})
            self.assertEqual(cf.read(DEPLOYMENTS + "/" + DEPLOYMENT), {"result": {}})
            for path in (VERSIONS + "latest?include=modules", "scripts/other/settings",
                         DEPLOYMENTS + "/../other"):
                with self.assertRaises(Refuse):
                    cf.read(path)
            self.assertEqual(read.call_count, 2)


if __name__ == "__main__":
    unittest.main()
