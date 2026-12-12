import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_live_activate import activate_live_once, successful_step, STAGE_STEP
from maximus_live_stage import PREVIOUS, PREVIOUS_DEPLOYMENT, CANDIDATE_DIGEST
from maximus_activate import DEPLOYMENTS
from maximus_stage_recovery import stamp
from test_maximus_live_entry import fixture, SHA
from maximus_live_entry import STAGE

TARGET = "32345678-1234-1234-1234-123456789abc"
DEPLOY = "42345678-1234-1234-1234-123456789abc"
WINDOW = (stamp("2026-12-12T21:00:00Z"), stamp("2026-12-12T21:01:00Z"))


class LiveActivation(unittest.TestCase):
    def test_exact_origin(self):
        _, responses, _, _, _ = fixture()
        run = responses["actions/runs/123"]
        run.update(status="completed", conclusion="success")
        step = {"name": STAGE_STEP, "status": "completed", "conclusion": "success",
                "started_at": "2026-12-12T21:00:00Z", "completed_at": "2026-12-12T21:01:00Z"}
        job = {"name": "stage", "run_id": 123, "run_attempt": 1, "head_sha": SHA,
               "status": "completed", "conclusion": "success", "steps": [step]}
        responses["actions/runs/123/attempts/1/jobs"] = {"total_count": 1, "jobs": [job]}
        req = lambda path, **kw: responses[path]
        self.assertEqual(successful_step(SHA, 123, STAGE, "stage", STAGE_STEP, req), WINDOW)
        for obj, key, wrong in ((step, "conclusion", "failure"), (job, "head_sha", "b"*40),
                                (run, "run_attempt", 2), (run, "actor", None)):
            prior = obj[key]
            obj[key] = wrong
            with self.assertRaises(Refuse):
                successful_step(SHA, 123, STAGE, "stage", STAGE_STEP, req)
            obj[key] = prior

    def run_case(self, mode):
        calls = []
        def create(path, payload):
            self.assertEqual(path, DEPLOYMENTS)
            self.assertEqual(payload, {"strategy": "percentage", "versions": [{"version_id": TARGET, "percentage": 100}]})
            calls.append(path)
            if mode == "ambiguous":
                raise RuntimeError("private")
            return {"success": True, "result": {"id": DEPLOY, **payload}}
        def probe():
            return {"unauthorized": 403, "authenticated_invalid": 400,
                    "exact_body_no_store": not (mode == "before" or (mode == "after" and calls))}
        row = {"id": DEPLOY, "created_on": "2026-12-12T21:03:00Z",
               "versions": [{"version_id": TARGET, "percentage": 100}]}
        with patch("maximus_live_activate.staged_pair", return_value="namespace"), \
             patch("maximus_live_activate.verify_route"), patch("maximus_live_activate.require_registered"), \
             patch("maximus_live_activate.verify_trial_deployment"), \
             patch("maximus_live_activate.latest_row", return_value=row):
            if mode == "ok":
                result = activate_live_once(None, create, lambda: {}, probe, lambda: True, TARGET, b"fixture", WINDOW)
                self.assertEqual(result["status"], "LIVE_UPDATE_ACTIVE_VERIFIED")
                self.assertFalse(result["real_delivery_verified"])
            else:
                with self.assertRaises(Refuse) as err:
                    activate_live_once(None, create, lambda: {}, probe, lambda: True, TARGET, b"fixture", WINDOW)
                self.assertNotIn("private", str(err.exception))
        self.assertEqual(len(calls), 0 if mode == "before" else 1)

    def test_one_write_and_readback(self):
        self.run_case("ok")

    def test_refusal_or_uncertainty_no_retry(self):
        for mode in ("before", "after", "ambiguous"):
            self.run_case(mode)


if __name__ == "__main__":
    unittest.main()
