import json
import unittest
from io import BytesIO
from maximus_deploy import Refuse, WORKER
from maximus_activate import DEPLOYMENTS, VERSIONS, APPROVED_URL
from maximus_activation_transport import RollbackCloudflare
from test_maximus_activation_transport import confirmation_fixture
from maximus_rollback import rollback_once, guarded_rollback
from maximus_version_safety import INITIAL_VERSION
from test_maximus_stage import fixture, TARGET, DIGEST
from maximus_stage import INITIAL_DIGEST
from test_maximus_activate import DEPLOYMENT


class Rollback(unittest.TestCase):
    def fixtures(self, failure=""):
        calls = []
        current = TARGET

        def read(path):
            calls.append(path)
            if path == "subdomain":
                return {"result": {"subdomain": "malyshev-lex"}}
            if path.startswith("workers?page="):
                return {"result": [{"name": WORKER}], "result_info": {"page": 1, "total_count": 1}}
            if path == DEPLOYMENTS + "?per_page=1":
                if failure == "readback" and any(isinstance(v, tuple) for v in calls):
                    raise Refuse("TEST")
                return {"result": {"deployments": [{"versions": [
                    {"version_id": current, "percentage": 100}]}]}}
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                ids = [INITIAL_VERSION, TARGET]
                if failure == "inventory":
                    ids.append("42345678-1234-1234-1234-123456789abc")
                return {"result": [{"id": i} for i in ids], "result_info": {"page": 1, "total_count": len(ids)}}
            if path == VERSIONS + INITIAL_VERSION + "?include=modules":
                return {"result": fixture()}
            if path == VERSIONS + TARGET + "?include=modules":
                value = fixture(True)
                if failure == "namespace":
                    value["bindings"][0]["namespace_id"] = "b" * 32
                return {"result": value}
            if path.endswith("/subdomain"):
                return {"result": {"enabled": True, "previews_enabled": failure == "route"}}
            self.fail("unexpected path " + path)

        def create(path, payload):
            nonlocal current
            calls.append(("write", path, payload))
            if failure == "not-switched":
                raise Refuse("TEST")
            current = INITIAL_VERSION
            if failure == "ambiguous":
                raise RuntimeError("private secret")
            return {"success": True, "result": {"id": DEPLOYMENT, **payload}}

        def telegram():
            calls.append("telegram")
            return {"identity": True, "url": APPROVED_URL if failure == "webhook" else "",
                    "has_custom_certificate": False, "pending_update_count": 4}

        def recheck():
            calls.append("main")
            if failure == "main":
                raise Refuse("MAIN_MOVED")

        def verify(reader, url, *, digest):
            self.assertEqual((url + "/telegram", digest), (APPROVED_URL, DIGEST))
            calls.append("disabled")
            return TARGET if failure == "probe" else INITIAL_VERSION

        return (read, create, telegram, recheck, TARGET), verify, calls

    def execute(self, failure=""):
        args, verify, calls = self.fixtures(failure)
        result = rollback_once(*args, digest=DIGEST, verify=verify)
        return result, calls

    def test_exact_initial_rollback_and_disabled_readback(self):
        result, calls = self.execute()
        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertEqual(result["version_id"], INITIAL_VERSION)
        self.assertEqual([x for x in calls if isinstance(x, tuple)], [
            ("write", DEPLOYMENTS, {"strategy": "percentage",
              "versions": [{"version_id": INITIAL_VERSION, "percentage": 100}]})])
        self.assertIn("disabled", calls)
        self.assertEqual(calls.count("telegram"), 3)

    def test_preflight_refuses_before_write(self):
        for failure, reason in (("namespace", "DO_NAMESPACE_CHANGED"),
                                ("inventory", "UNEXPECTED_VERSION_INVENTORY"),
                                ("route", "ROUTE_READBACK_REQUIRED"),
                                ("webhook", "TELEGRAM_NOT_READY"),
                                ("main", "MAIN_MOVED")):
            args, verify, calls = self.fixtures(failure)
            with self.subTest(failure=failure), self.assertRaisesRegex(Refuse, reason):
                rollback_once(*args, digest=DIGEST, verify=verify)
            self.assertFalse(any(isinstance(x, tuple) for x in calls))

    def test_ambiguous_write_only_once_and_never_accepted(self):
        result, calls = self.execute("ambiguous")
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["reason"], "ROLLBACK_WRITE_UNCERTAIN")
        self.assertTrue(result["disabled_readback"])
        self.assertNotIn("private secret", str(result))
        self.assertEqual(len([v for v in calls if isinstance(v, tuple)]), 1)

    def test_failed_readbacks_require_review(self):
        for failure, reason in (("not-switched", "ROLLBACK_ACTIVE_VERSION_MISMATCH"),
                                ("readback", "ROLLBACK_READBACK_UNAVAILABLE"),
                                ("probe", "ROLLBACK_FINAL_READBACK_FAILED")):
            result, calls = self.execute(failure)
            self.assertEqual(result["status"], "REVIEW")
            self.assertEqual(result["reason"], reason)
            self.assertEqual(len([v for v in calls if isinstance(v, tuple)]), 1)

    def test_rollback_transport_is_fixed_and_never_forces(self):
        cf = RollbackCloudflare("a" * 32, "synthetic-token")
        requests = []
        payload = {"strategy": "percentage", "versions": [{"version_id": INITIAL_VERSION, "percentage": 100}]}
        class Opener:
            def open(self, request, timeout):
                requests.append(request)
                return BytesIO(json.dumps({"success": True, "result": {"id": DEPLOYMENT, **payload}}).encode())
        cf.opener = Opener()
        confirmation_fixture(cf, INITIAL_VERSION)
        self.assertEqual(cf.create_deployment(DEPLOYMENTS, payload)["result"]["versions"], payload["versions"])
        self.assertEqual(json.loads(requests[0].data), payload)
        for path, body in ((DEPLOYMENTS+"?force=true", payload),
                           (DEPLOYMENTS, payload | {"force": True}),
                           (DEPLOYMENTS, payload | {"versions": [{"version_id": TARGET, "percentage": 100}]})):
            with self.assertRaisesRegex(Refuse, "UNAPPROVED_DEPLOYMENT_WRITE"):
                cf.create_deployment(path, body)
        self.assertEqual(len(requests), 1)

    def test_guarded_rollback_requires_exact_provenance(self):
        main = "a" * 40
        for evidence in (None, {}, {"target": INITIAL_VERSION, "module_sha256": INITIAL_DIGEST},
                         {"target": TARGET, "module_sha256": "b" * 64}):
            with self.assertRaisesRegex(Refuse, "ROLLBACK_PROVENANCE_REQUIRED"):
                guarded_rollback(None, None, None, lambda: self.fail("unexpected recheck"),
                                 TARGET, main, provenance=lambda *a: evidence,
                                 rollback=lambda *a: self.fail("unexpected rollback"))
        calls = []
        def prove(target, source):
            calls.append(("prove", target, source))
            return {"target": target, "module_sha256": INITIAL_DIGEST}
        def rollback(*args):
            calls.append(("rollback", args[-1]))
            return {"status": "ROLLED_BACK"}
        result = guarded_rollback(None, None, None, lambda: calls.append("gate"), TARGET, main,
                                  provenance=prove, rollback=rollback)
        self.assertEqual(result["status"], "ROLLED_BACK")
        self.assertEqual(calls, [("prove", TARGET, main), "gate", ("rollback", TARGET)])

    def test_guarded_rollback_provenance_or_main_failure_stops(self):
        def refuse(*a):
            raise Refuse("TEST")
        for provenance, recheck in ((refuse, lambda: None),
                (lambda *a: {"target": TARGET, "module_sha256": INITIAL_DIGEST}, refuse)):
            with self.assertRaisesRegex(Refuse, "TEST"):
                guarded_rollback(None, None, None, recheck, TARGET, "a" * 40,
                                 provenance=provenance,
                                 rollback=lambda *a: self.fail("unexpected rollback"))


if __name__ == "__main__":
    unittest.main()
