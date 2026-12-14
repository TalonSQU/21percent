import unittest
from unittest.mock import patch
from maximus_deploy import Refuse, WORKER
from maximus_activate import DEPLOYMENTS, VERSIONS, APPROVED_URL
from maximus_version_safety import INITIAL_VERSION
from maximus_live_stage import PREVIOUS
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT
from maximus_migration_stage import BASE_INVENTORY
from maximus_migration_restore import restore_migration_once
from test_maximus_stage import fixture, DIGEST as OLD_DIGEST
from test_maximus_live_stage import previous, registered, DATA, DIGEST
from test_maximus_live_snapshot import STAGE_WINDOW, ACTIVE_WINDOW
from test_maximus_migration_stage import accepted, migrated, NEW, NEW_DATA, NEW_DIGEST, CREATED

WINDOW = ("2026-12-14T09:29:00Z", "2026-12-14T09:31:00Z")
DEPLOY = "52345678-1234-1234-1234-123456789abc"
DEPLOY_TIME = "2026-12-14T09:32:00Z"
ROLLBACK = "62345678-1234-1234-1234-123456789abc"
ROLLBACK_TIME = "2026-12-14T09:36:00Z"
ACTIVATION_WINDOW = ("2026-12-14T09:31:30Z", "2026-12-14T09:33:00Z")
ROLLBACK_WINDOW = ("2026-12-14T09:35:00Z", "2026-12-14T09:37:00Z")
RESTORE = "72345678-1234-1234-1234-123456789abc"
RESTORE_TIME = "2026-12-14T09:40:00Z"


class MigrationRestore(unittest.TestCase):
    def setUp(self):
        for module in ("maximus_migration_activate", "maximus_migration_stage"):
            for name, value in (("CANDIDATE_DIGEST", DIGEST), ("MIGRATION_DIGEST", NEW_DIGEST),
                                ("ACCEPTED_BYTES", len(DATA)), ("MIGRATION_BYTES", len(NEW_DATA))):
                p = patch(module + "." + name, value)
                p.start()
                self.addCleanup(p.stop)
        for name in ("maximus_migration_activate.INITIAL_DIGEST", "maximus_live_stage.INITIAL_DIGEST"):
            p = patch(name, OLD_DIGEST)
            p.start()
            self.addCleanup(p.stop)

    def harness(self, mode="ok"):
        writes, reads = [], []
        def read(path):
            reads.append(path)
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                ids = BASE_INVENTORY if mode == "absent" else BASE_INVENTORY | {NEW}
                rows = [{"id": uid, "created_on": CREATED if uid == NEW else STAGE_WINDOW[0].isoformat()}
                        for uid in sorted(ids)]
                return {"result": rows, "result_info": {"page": 1, "total_count": len(rows)}}
            if path.endswith("?include=modules"):
                uid = path.split("/")[-1].split("?")[0]
                row = {INITIAL_VERSION: fixture(), PREVIOUS: previous(),
                       ACCEPTED_VERSION: accepted(), NEW: migrated()}[uid]
                if uid == NEW and (mode == "module" or (mode == "postmodule" and writes)):
                    row["modules"][0]["content_base64"] = "eA=="
                if uid == NEW and mode == "namespace":
                    row["bindings"][0]["namespace_id"] = "b" * 32
                if uid == NEW and mode == "window":
                    row["created_on"] = DEPLOY_TIME
                return {"result": row}
            if path.startswith(DEPLOYMENTS):
                uid, ident, created = ((NEW, RESTORE, RESTORE_TIME) if writes else
                                        (ACCEPTED_VERSION, ROLLBACK, ROLLBACK_TIME))
                if mode == "wrong_origin" and not writes:
                    ident = ACCEPTED_DEPLOYMENT
                row = {"id": ident, "created_on": created, "source": "api", "strategy": "percentage",
                       "versions": [{"version_id": uid, "percentage": 99 if mode == "traffic" or
                                      (mode == "posttraffic" and writes) else 100}]}
                return {"result": row if path == DEPLOYMENTS + "/" + ident else {"deployments": [row]}}
            if path == "subdomain":
                sub = APPROVED_URL.removeprefix("https://" + WORKER + ".").split(".workers.dev/")[0]
                return {"result": {"subdomain": sub}}
            if path.startswith("workers?page="):
                return {"result": [{"name": WORKER}], "result_info": {"page": 1, "total_count": 1}}
            if path == "scripts/" + WORKER + "/settings":
                return {"result": accepted()}
            if path == "scripts/" + WORKER + "/subdomain":
                return {"result": {"enabled": True, "previews_enabled": False}}
            self.fail("unexpected read " + path)
        def create(path, payload):
            self.assertEqual(path, DEPLOYMENTS)
            self.assertEqual(payload, {"strategy": "percentage", "versions": [{"version_id": NEW, "percentage": 100}]})
            writes.append(payload)
            if mode == "uncertain":
                raise RuntimeError("synthetic-secret")
            return {"success": True, "result": {"id": DEPLOY if mode == "reused_id" else RESTORE, **payload}}
        def probe():
            return {"unauthorized": 403, "authenticated_invalid": 400,
                    "exact_body_no_store": not (mode == "probe" or (mode == "postprobe" and writes))}
        def invoke():
            return restore_migration_once(read, create,
                lambda: registered() | ({"url": ""} if mode == "webhook" else {}),
                probe, lambda: mode != "admission", NEW, DATA,
                NEW_DATA if mode != "digest" else b"wrong", WINDOW,
                DEPLOY, ACTIVATION_WINDOW if mode != "activation_time" else WINDOW,
                DEPLOY if mode == "same_origin" else ROLLBACK,
                ROLLBACK_WINDOW if mode != "rollback_time" else ACTIVATION_WINDOW,
                provenance=lambda: (STAGE_WINDOW, ACTIVE_WINDOW))
        return writes, reads, invoke

    def test_exact_four_versions_and_one_restoration(self):
        writes, _, invoke = self.harness()
        result = invoke()
        self.assertEqual(result["status"], "MIGRATION_RESTORE_VERIFIED")
        self.assertEqual(result["version"], NEW)
        self.assertEqual(result["deployment_id"], RESTORE)
        for flag in ("real_delivery_verified", "global_propagation_verified", "storage_restored", "final_acceptance_verified"):
            self.assertIs(result[flag], False)
        self.assertNotIn("a" * 32, str(result))
        with self.assertRaises(Refuse):
            invoke()
        self.assertEqual(len(writes), 1)

    def test_prewrite_refusal(self):
        for mode in ("admission", "digest", "absent", "module", "namespace", "window", "traffic", "probe", "webhook", "wrong_origin", "activation_time", "same_origin", "rollback_time"):
            with self.subTest(mode=mode):
                writes, reads, invoke = self.harness(mode)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(writes, [])
                if mode in ("admission", "digest"):
                    self.assertEqual(reads, [])

    def test_postwrite_uncertainty_no_retry(self):
        for mode in ("uncertain", "postmodule", "posttraffic", "postprobe", "reused_id"):
            with self.subTest(mode=mode):
                writes, _, invoke = self.harness(mode)
                with self.assertRaisesRegex(Refuse, "MIGRATION_RESTORE_REVIEW_REQUIRED") as error:
                    invoke()
                self.assertNotIn("synthetic-secret", str(error.exception))
                self.assertEqual(len(writes), 1)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(len(writes), 1)


if __name__ == "__main__":
    unittest.main()
