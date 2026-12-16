import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_activate import DEPLOYMENTS, VERSIONS
from maximus_event_switch import activate_event_once, rollback_event_once
from test_maximus_event_stage import (EventStageTests, active, candidate, NEW, NEW_DATA,
    DATA, CREATED, BASE_IDS, RESTORED_VERSION, RESTORATION_DEPLOYMENT, RESTORATION_WINDOW, STAGE_WINDOW)
from test_maximus_live_stage import registered

STAGED = ("2026-12-15T13:09:00Z", "2026-12-15T13:11:00Z")
ACTIVATED = ("2026-12-15T13:12:00Z", "2026-12-15T13:14:00Z")
ACTIVATION = "62345678-1234-1234-1234-123456789abc"
ROLLBACK = "72345678-1234-1234-1234-123456789abc"


class EventSwitchTests(unittest.TestCase):
    def setUp(self):
        # Reuse the synthetic digest fixture without changing production pins.
        fixture = EventStageTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)

    def harness(self, rollback=False, mode="ok"):
        writes = []
        previous = (NEW, ACTIVATION, ACTIVATED[0]) if rollback else (
            RESTORED_VERSION, RESTORATION_DEPLOYMENT, RESTORATION_WINDOW[0])
        next_state = (RESTORED_VERSION, ROLLBACK, "2026-12-15T13:15:00Z") if rollback else (
            NEW, ACTIVATION, ACTIVATED[0])
        def read(path):
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                ids = BASE_IDS if mode == "absent" else BASE_IDS | {NEW}
                rows = [{"id": uid, "created_on": CREATED if uid == NEW else STAGE_WINDOW[0]}
                        for uid in sorted(ids)]
                return {"result": rows, "result_info": {"page": 1, "total_count": len(rows)}}
            if path == VERSIONS + RESTORED_VERSION + "?include=modules":
                return {"result": active()}
            if path == VERSIONS + NEW + "?include=modules":
                row = candidate()
                if mode == "module" or (mode == "postmodule" and writes):
                    row["modules"][0]["content_base64"] = "eA=="
                if mode == "namespace":
                    row["bindings"][0]["namespace_id"] = "b"*32
                if mode == "window":
                    row["created_on"] = ACTIVATED[1]
                return {"result": row}
            if path.startswith(DEPLOYMENTS):
                uid, ident, created = next_state if writes else previous
                row = {"id": ident, "created_on": created, "source": "api", "strategy": "percentage",
                       "versions": [{"version_id": uid, "percentage": 99 if mode == "traffic" or
                                     (mode == "posttraffic" and writes) else 100}]}
                return {"result": row if path == DEPLOYMENTS + "/" + ident else {"deployments": [row]}}
            self.fail("unexpected read")
        def verify(read, uid, deployment, *, window):
            from maximus_stage_recovery import stamp
            expected, ident, created = next_state if writes else previous
            return uid == expected and deployment == ident and stamp(window[0]) <= stamp(created) <= stamp(window[1])
        def create(path, payload):
            self.assertEqual(path, DEPLOYMENTS)
            self.assertEqual(payload, {"strategy": "percentage",
                                       "versions": [{"version_id": next_state[0], "percentage": 100}]})
            writes.append(payload)
            if mode == "uncertain":
                raise RuntimeError("synthetic-secret")
            return {"success": True, "result": {"id": next_state[1], **payload}}
        def probe():
            return {"unauthorized": 403, "authenticated_invalid": 400,
                    "exact_body_no_store": not (mode == "probe" or (mode == "postprobe" and writes))}
        def invoke():
            with patch("maximus_event_switch.verify_trial_deployment", side_effect=verify), \
                 patch("maximus_event_switch.verify_route"):
                args = (read, create, lambda: registered() | ({"url": ""} if mode == "webhook" else {}),
                        probe, lambda: mode != "admission", NEW, DATA,
                        NEW_DATA if mode != "digest" else b"wrong", STAGED)
                if rollback:
                    return rollback_event_once(*args, ACTIVATION,
                        RESTORATION_WINDOW if mode == "origin" else ACTIVATED)
                return activate_event_once(*args)
        return writes, invoke

    def test_activation_and_separate_rollback(self):
        for rollback, expected in ((False, "EVENT_ACTIVE_VERIFIED"), (True, "EVENT_ROLLBACK_VERIFIED")):
            with self.subTest(rollback=rollback):
                writes, invoke = self.harness(rollback)
                result = invoke()
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["version"], RESTORED_VERSION if rollback else NEW)
                for flag in ("next_write_authorized", "storage_restored", "storage_contents_verified",
                             "real_delivery_verified", "global_propagation_verified"):
                    self.assertIs(result[flag], False)
                self.assertEqual(len(writes), 1)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(len(writes), 1)

    def test_prewrite_refusals(self):
        for rollback in (False, True):
            for mode in ("admission", "digest", "absent", "module", "namespace", "window", "traffic", "probe", "webhook"):
                with self.subTest(rollback=rollback, mode=mode):
                    writes, invoke = self.harness(rollback, mode)
                    with self.assertRaises(Refuse):
                        invoke()
                    self.assertEqual(writes, [])
        writes, invoke = self.harness(True, "origin")
        with self.assertRaises(Refuse):
            invoke()
        self.assertEqual(writes, [])

    def test_postwrite_review_without_retry(self):
        for rollback in (False, True):
            for mode in ("uncertain", "postmodule", "posttraffic", "postprobe"):
                with self.subTest(rollback=rollback, mode=mode):
                    writes, invoke = self.harness(rollback, mode)
                    with self.assertRaisesRegex(Refuse, "EVENT_SWITCH_REVIEW_REQUIRED") as error:
                        invoke()
                    self.assertNotIn("synthetic-secret", str(error.exception))
                    self.assertEqual(len(writes), 1)
                    with self.assertRaises(Refuse):
                        invoke()
                    self.assertEqual(len(writes), 1)
