import unittest
from unittest.mock import patch
from datetime import timedelta
from maximus_deploy import Refuse, WORKER
from maximus_activate import DEPLOYMENTS, VERSIONS, APPROVED_URL
from maximus_live_stage import PREVIOUS, verify_live_version
from maximus_live_snapshot import (ACCEPTED_SHA, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT,
    STAGE_RUN, ACTIVATE_RUN, ACCEPT_RUN, reviewed_windows, read_accepted_snapshot)
from maximus_stage_recovery import stamp
from maximus_version_safety import INITIAL_VERSION
from test_maximus_stage import fixture, DIGEST as OLD_DIGEST
from test_maximus_live_stage import previous, target, registered, DATA, DIGEST

STAGE_WINDOW = (stamp("2026-12-13T06:00:00Z"), stamp("2026-12-13T06:01:00Z"))
ACTIVE_WINDOW = (stamp("2026-12-13T06:02:00Z"), stamp("2026-12-13T06:03:00Z"))
ACCEPT_WINDOW = (ACTIVE_WINDOW[1] + timedelta(minutes=5), ACTIVE_WINDOW[1] + timedelta(minutes=6))


class LiveSnapshot(unittest.TestCase):
    def setUp(self):
        for name, value in (("maximus_live_snapshot.CANDIDATE_DIGEST", DIGEST),
                            ("maximus_live_activate.INITIAL_DIGEST", OLD_DIGEST),
                            ("maximus_live_stage.INITIAL_DIGEST", OLD_DIGEST)):
            p = patch(name, value)
            p.start()
            self.addCleanup(p.stop)
        # Reuse actual historical staged_pair and all metadata checks with
        # explicitly synthetic module bytes; only digest pins are substituted.
        p = patch("maximus_live_activate.verify_live_version",
                  side_effect=lambda *args: verify_live_version(*args, digest=DIGEST))
        p.start()
        self.addCleanup(p.stop)

    def test_exact_reviewed_origin_and_chronology(self):
        request = object()
        with patch("maximus_live_snapshot.successful_step",
                   side_effect=[STAGE_WINDOW, ACTIVE_WINDOW, ACCEPT_WINDOW]) as step:
            self.assertEqual(reviewed_windows(request), (STAGE_WINDOW, ACTIVE_WINDOW))
            self.assertEqual([call.args[:2] for call in step.call_args_list],
                             [(ACCEPTED_SHA, STAGE_RUN), (ACCEPTED_SHA, ACTIVATE_RUN),
                              (ACCEPTED_SHA, ACCEPT_RUN)])
            self.assertTrue(all(call.args[-1] is request for call in step.call_args_list))
        with patch("maximus_live_snapshot.successful_step",
                   side_effect=[STAGE_WINDOW, ACTIVE_WINDOW, ACTIVE_WINDOW]):
            with self.assertRaises(Refuse):
                reviewed_windows(request)
        with patch("maximus_live_snapshot.successful_step", side_effect=Refuse("HISTORY_REFUSED")):
            with self.assertRaises(Refuse):
                reviewed_windows(request)

    def harness(self, mode="ok"):
        calls = []
        telegram_calls = []
        admission_calls = []
        state = target() | {"id": ACCEPTED_VERSION, "created_on": STAGE_WINDOW[0].isoformat()}
        initial, prior = fixture(), previous()
        if mode == "module":
            state["modules"][0]["content_base64"] = "eA=="
        if mode == "migration":
            state["migrations"] = {"new_sqlite_classes": ["Other"]}
        if mode == "flag":
            state["bindings"][1]["text"] = "0"
        if mode == "secret":
            state["bindings"][2]["text"] = "synthetic-private-value"
        def read(path):
            calls.append(path)
            if path.startswith(DEPLOYMENTS):
                row = {"id": ACCEPTED_DEPLOYMENT, "created_on": ACTIVE_WINDOW[0].isoformat(),
                       "source": "api", "strategy": "percentage",
                       "versions": [{"version_id": ACCEPTED_VERSION, "percentage": 100}]}
                if mode == "deployment_drift" and len(telegram_calls) == 2:
                    row["id"] = PREVIOUS
                if mode == "split":
                    row["versions"][0]["percentage"] = 99
                return {"result": row if path == DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT
                        else {"deployments": [row]}}
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                rows = [{"id": uid, "created_on": STAGE_WINDOW[0].isoformat()}
                        for uid in (INITIAL_VERSION, PREVIOUS, ACCEPTED_VERSION)]
                if mode == "inventory":
                    rows.append({"id": "42345678-1234-1234-1234-123456789abc"})
                return {"result": rows, "result_info": {"page": 1, "total_count": len(rows)}}
            if path.endswith("?include=modules"):
                values = {INITIAL_VERSION: initial, PREVIOUS: prior, ACCEPTED_VERSION: state}
                uid = path.split("/")[-1].split("?")[0]
                return {"result": values[uid]}
            if path == "subdomain":
                sub = APPROVED_URL.removeprefix("https://" + WORKER + ".").split(".workers.dev/")[0]
                return {"result": {"subdomain": sub}}
            if path.startswith("workers?page="):
                return {"result": [{"name": WORKER}], "result_info": {"page": 1, "total_count": 1}}
            if path == "scripts/" + WORKER + "/settings":
                value = target()
                if mode == "namespace_drift" and telegram_calls:
                    value["bindings"][0]["namespace_id"] = "b" * 32
                return {"result": value}
            if path == "scripts/" + WORKER + "/subdomain":
                return {"result": {"enabled": True, "previews_enabled": mode == "route"}}
            self.fail("unexpected read path " + path)
        def telegram():
            telegram_calls.append(True)
            value = registered() | {"pending_update_count": len(telegram_calls)}
            if mode == "webhook_drift" and len(telegram_calls) == 2:
                value["url"] = ""
            return value
        def admission():
            admission_calls.append(True)
            return mode != "admission" and not (mode == "late_admission" and len(admission_calls) == 3)
        def invoke():
            return read_accepted_snapshot(read, telegram, admission,
                DATA if mode != "bundle" else b"wrong",
                provenance=lambda: (STAGE_WINDOW, ACTIVE_WINDOW))
        return calls, telegram_calls, admission_calls, invoke

    def test_real_read_contract_and_privacy(self):
        calls, telegram, admit, invoke = self.harness()
        result = invoke()
        self.assertEqual(result["status"], "ACCEPTED_LIVE_SNAPSHOT_VERIFIED")
        self.assertEqual(result["module_sha256"], DIGEST)
        self.assertEqual(result["traffic_percent"], 100)
        self.assertEqual(len(telegram), 2)
        self.assertEqual(len(admit), 3)
        self.assertEqual(calls.count(DEPLOYMENTS + "?per_page=1"), 4)
        self.assertEqual(calls.count(DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT), 2)
        for key in ("database_contents_verified", "real_delivery_verified",
                    "write_attempted", "deployment_authorized"):
            self.assertIs(result[key], False)
        self.assertNotIn("a" * 32, str(result))
        self.assertNotIn("content_base64", str(result))
        self.assertNotIn("pending_update_count", result)

    def test_refuse_drift_and_invalid_evidence(self):
        for mode in ("module", "migration", "flag", "secret", "deployment_drift",
                     "split", "inventory", "namespace_drift", "route", "webhook_drift",
                     "admission", "late_admission", "bundle"):
            with self.subTest(mode=mode):
                calls, _, _, invoke = self.harness(mode)
                with self.assertRaises(Refuse) as err:
                    invoke()
                self.assertNotIn("synthetic-private-value", str(err.exception))
                if mode in ("admission", "bundle"):
                    self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
