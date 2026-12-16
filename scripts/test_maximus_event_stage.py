import base64
import hashlib
import unittest
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_event_stage import (BASE_IDS, RESTORED_VERSION, RESTORATION_DEPLOYMENT,
    RESTORATION_WINDOW, STAGE_WINDOW, INHERITED, VERSIONS, event_payload,
    verify_event_candidate, stage_event_once)
from test_maximus_live_stage import target, registered, DATA

NEW = "52345678-1234-1234-1234-123456789abc"
NEW_DATA = b"export default {fetch(){return new Response('event')}};"
CREATED = "2026-12-15T13:10:00Z"


def active():
    return target() | {"id": RESTORED_VERSION, "created_on": STAGE_WINDOW[0]}


def candidate():
    value = active() | {"id": NEW, "created_on": CREATED}
    value["modules"][0]["content_base64"] = base64.b64encode(NEW_DATA).decode()
    return value


class EventStageTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("MIGRATION_BYTES", len(DATA)), ("MIGRATION_DIGEST", hashlib.sha256(DATA).hexdigest()),
                            ("EVENT_BYTES", len(NEW_DATA)), ("EVENT_DIGEST", hashlib.sha256(NEW_DATA).hexdigest())):
            p = patch("maximus_event_stage." + name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_exact_payload_and_no_lifecycle(self):
        payload = event_payload(active(), DATA, NEW_DATA)
        self.assertIs(payload["deploy"], False)
        self.assertEqual(payload["bindings"][:3], [
            {"name": name, "type": "inherit", "version_id": RESTORED_VERSION} for name in INHERITED])
        self.assertEqual(payload["bindings"][3], {"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"})
        self.assertFalse({"migrations", "exports", "containers", "env"} & payload.keys())
        self.assertTrue(verify_event_candidate(active(), candidate(), NEW, DATA, NEW_DATA))

    def test_candidate_metadata_refusals(self):
        for change in ({"id": RESTORED_VERSION}, {"migrations": {"new_sqlite_classes": ["Other"]}},
                       {"limits": {"cpu_ms": 99}}, {"exports": {"Other": {}}},
                       {"compatibility_flags": ["nodejs_compat"]}):
            with self.subTest(change=change), self.assertRaises(Refuse):
                verify_event_candidate(active(), candidate() | change, NEW, DATA, NEW_DATA)
        row = candidate()
        row["bindings"][0]["namespace_id"] = "b"*32
        with self.assertRaises(Refuse):
            verify_event_candidate(active(), row, NEW, DATA, NEW_DATA)

    def harness(self, mode="ok"):
        writes = []
        ids = set(BASE_IDS)
        if mode == "extra":
            ids.add(NEW)
        def read(path):
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                return {"result": [{"id": uid, "created_on": CREATED if uid == NEW else STAGE_WINDOW[0]}
                                    for uid in sorted(ids)],
                        "result_info": {"page": 1, "total_count": len(ids)}}
            if path == VERSIONS + RESTORED_VERSION + "?include=modules":
                return {"result": active()}
            if path == VERSIONS + NEW + "?include=modules":
                row = candidate()
                if mode == "module":
                    row["modules"][0]["content_base64"] = "eA=="
                if mode == "time":
                    row["created_on"] = STAGE_WINDOW[0]
                return {"result": row}
            self.fail("unexpected read")
        def verify(read, uid, deployment, *, window):
            self.assertEqual((uid, deployment, window),
                             (RESTORED_VERSION, RESTORATION_DEPLOYMENT, RESTORATION_WINDOW))
            return not (mode == "traffic" and writes)
        def create(path, payload):
            self.assertEqual(path, VERSIONS.rstrip("/"))
            self.assertIs(payload["deploy"], False)
            writes.append(payload)
            ids.add(NEW)
            if mode == "uncertain":
                raise RuntimeError("synthetic-secret")
            return {"result": {"id": NEW}}
        def invoke():
            with patch("maximus_event_stage.verify_trial_deployment", side_effect=verify), \
                 patch("maximus_event_stage.verify_route"):
                return stage_event_once(read, create,
                    lambda: registered() | ({"url": ""} if mode == "webhook" else {}),
                    lambda: mode != "admission", DATA,
                    NEW_DATA if mode != "digest" else b"wrong")
        return writes, invoke

    def test_one_upload_and_no_repeat(self):
        writes, invoke = self.harness()
        result = invoke()
        self.assertEqual(result["status"], "EVENT_STAGE_VERIFIED")
        self.assertFalse(result["deployment_authorized"])
        self.assertFalse(result["storage_contents_verified"])
        self.assertEqual(len(writes), 1)
        with self.assertRaises(Refuse):
            invoke()
        self.assertEqual(len(writes), 1)

    def test_prewrite_refusal(self):
        for mode in ("extra", "admission", "digest", "webhook"):
            with self.subTest(mode=mode):
                writes, invoke = self.harness(mode)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(writes, [])

    def test_uncertain_write_requires_review(self):
        for mode in ("uncertain", "module", "time", "traffic"):
            with self.subTest(mode=mode):
                writes, invoke = self.harness(mode)
                with self.assertRaisesRegex(Refuse, "EVENT_STAGE_REVIEW_REQUIRED"):
                    invoke()
                self.assertEqual(len(writes), 1)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(len(writes), 1)


class EventTransportTests(unittest.TestCase):
    setUp = EventStageTests.setUp

    def fixture(self, *, extra=False, moved=False, uncertain=False,
                old_ack=False, bad_webhook=False, no_admission=False):
        import json
        from io import BytesIO
        from urllib.error import URLError
        from maximus_activate import DEPLOYMENTS
        from maximus_deploy import WORKER
        from maximus_event_transport import EventStagingCloudflare, LIST, ACTIVE
        posts, gets = [], []
        ids = set(BASE_IDS) | ({NEW} if extra else set())
        deployment = {"id": NEW if moved else RESTORATION_DEPLOYMENT,
                      "source": "api", "strategy": "percentage",
                      "created_on": RESTORATION_WINDOW[0],
                      "versions": [{"version_id": RESTORED_VERSION, "percentage": 100}]}

        def reply(value, **metadata):
            return BytesIO(json.dumps({"success": True, "result": value, **metadata}).encode())

        class Opener:
            def open(self, request, timeout):
                path = request.full_url.split("/workers/", 1)[1]
                if request.get_method() == "POST":
                    posts.append((path, json.loads(request.data)))
                    ids.add(NEW)
                    if uncertain:
                        raise URLError("synthetic transport uncertainty")
                    return reply({"id": RESTORED_VERSION if old_ack else NEW,
                                  "private": "synthetic-secret"})
                gets.append(path)
                if path == LIST:
                    return reply([{"id": uid, "created_on": CREATED if uid == NEW
                                   else STAGE_WINDOW[0]} for uid in sorted(ids)],
                                 result_info={"page": 1, "total_count": len(ids)})
                if path == ACTIVE:
                    return reply(active())
                if path == VERSIONS + NEW + "?include=modules":
                    return reply(candidate())
                if path == DEPLOYMENTS + "?per_page=1":
                    return reply({"deployments": [deployment]})
                if path == DEPLOYMENTS + "/" + RESTORATION_DEPLOYMENT:
                    return reply(deployment)
                if path == "subdomain":
                    return reply({"subdomain": "malyshev-lex"})
                if path.startswith("workers?page="):
                    return reply([{"name": WORKER}], result_info={"page": 1, "total_count": 1})
                if path == "scripts/" + WORKER + "/settings":
                    return reply(active())
                if path == "scripts/" + WORKER + "/subdomain":
                    return reply({"enabled": True, "previews_enabled": False})
                raise AssertionError("unexpected path")

        gate = lambda: not no_admission
        telegram = lambda: registered() | ({"url": ""} if bad_webhook else {})
        cf = EventStagingCloudflare("a"*32, "synthetic-token", DATA, NEW_DATA,
                                    gate, telegram)
        cf.opener = Opener()
        return cf, posts, gets, gate, telegram

    def test_exact_wire_and_readback(self):
        cf, posts, gets, gate, telegram = self.fixture()
        result = stage_event_once(cf.read, cf.create_version, telegram, gate, DATA, NEW_DATA)
        self.assertEqual(result["status"], "EVENT_STAGE_VERIFIED")
        expected = event_payload(active(), DATA, NEW_DATA)
        del expected["deploy"]
        self.assertEqual(posts, [(VERSIONS.rstrip("/") + "?deploy=false", expected)])
        self.assertIn(VERSIONS + NEW + "?include=modules", gets)
        self.assertFalse(result["deployment_authorized"])
        with self.assertRaises(Refuse):
            cf.create_version(VERSIONS.rstrip("/"), event_payload(active(), DATA, NEW_DATA))
        self.assertEqual(len(posts), 1)

    def test_unapproved_reads_and_payloads(self):
        cf, posts, gets, _, _ = self.fixture()
        for path in (VERSIONS + NEW + "?include=modules",
                     VERSIONS + "latest?include=modules", "scripts/other/settings",
                     "workers?page=101&per_page=100&order_by=name&order=asc"):
            with self.assertRaises(Refuse):
                cf.read(path)
        self.assertEqual(gets, [])
        payload = event_payload(active(), DATA, NEW_DATA)
        for wrong in (payload | {"deploy": True}, payload | {"migrations": {}},
                      payload | {"bindings": []}):
            with self.assertRaises(Refuse):
                cf.create_version(VERSIONS.rstrip("/"), wrong)
        with self.assertRaises(Refuse):
            cf.create_version(VERSIONS.rstrip("/") + "?deploy=true", payload)
        self.assertEqual(posts, [])

    def test_prewrite_guards(self):
        for option in ("extra", "moved", "bad_webhook", "no_admission"):
            with self.subTest(option=option):
                cf, posts, _, _, _ = self.fixture(**{option: True})
                with self.assertRaises(Refuse):
                    cf.create_version(VERSIONS.rstrip("/"), event_payload(active(), DATA, NEW_DATA))
                self.assertEqual(posts, [])

    def test_uncertain_or_old_ack_never_retried(self):
        for option in ("uncertain", "old_ack"):
            with self.subTest(option=option):
                cf, posts, _, _, _ = self.fixture(**{option: True})
                for _ in range(2):
                    with self.assertRaises(Refuse):
                        cf.create_version(VERSIONS.rstrip("/"), event_payload(active(), DATA, NEW_DATA))
                self.assertEqual(len(posts), 1)
                with self.assertRaises(Refuse):
                    cf.read(VERSIONS + NEW + "?include=modules")
