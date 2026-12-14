import base64
import hashlib
import unittest
from unittest.mock import patch
from maximus_deploy import Refuse, WORKER
from maximus_activate import DEPLOYMENTS, VERSIONS, APPROVED_URL
from maximus_version_safety import INITIAL_VERSION
from maximus_live_stage import PREVIOUS, verify_live_version
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT
from maximus_migration_stage import (BASE_INVENTORY, migration_payload, verify_candidate,
                                     stage_migration_once, INHERITED)
from maximus_stage_recovery import stamp
from test_maximus_stage import fixture, DIGEST as OLD_DIGEST
from test_maximus_live_stage import previous, target, registered, DATA, DIGEST
from test_maximus_live_snapshot import STAGE_WINDOW, ACTIVE_WINDOW

NEW = "42345678-1234-1234-1234-123456789abc"
NEW_DATA = b"export default {fetch(){return new Response('migration')}};"
NEW_DIGEST = hashlib.sha256(NEW_DATA).hexdigest()
CREATED = "2026-12-14T09:30:00Z"


def accepted():
    return target() | {"id": ACCEPTED_VERSION, "created_on": STAGE_WINDOW[0].isoformat()}


def migrated():
    value = accepted() | {"id": NEW, "created_on": CREATED}
    value["modules"][0]["content_base64"] = base64.b64encode(NEW_DATA).decode()
    return value


class MigrationStage(unittest.TestCase):
    def setUp(self):
        for name, value in (("maximus_migration_stage.CANDIDATE_DIGEST", DIGEST),
                            ("maximus_migration_stage.MIGRATION_DIGEST", NEW_DIGEST),
                            ("maximus_migration_stage.MIGRATION_BYTES", len(NEW_DATA)),
                            ("maximus_migration_stage.ACCEPTED_BYTES", len(DATA)),
                            ("maximus_live_activate.INITIAL_DIGEST", OLD_DIGEST),
                            ("maximus_live_stage.INITIAL_DIGEST", OLD_DIGEST)):
            p = patch(name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch("maximus_live_activate.verify_live_version",
                  side_effect=lambda *args: verify_live_version(*args, digest=DIGEST))
        p.start()
        self.addCleanup(p.stop)

    def test_exact_payload_and_no_lifecycle_changes(self):
        p = migration_payload(accepted(), NEW_DATA)
        self.assertIs(p["deploy"], False)
        self.assertEqual(p["bindings"][:3], [
            {"name": name, "type": "inherit", "version_id": ACCEPTED_VERSION} for name in INHERITED])
        self.assertEqual(p["bindings"][3], {"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"})
        self.assertFalse({"migrations", "exports", "containers", "env"} & p.keys())
        self.assertTrue(verify_candidate(accepted(), migrated(), NEW, NEW_DATA))
        for changes in ({"migrations": {"new_sqlite_classes": ["Other"]}},
                        {"exports": {"Other": {"type": "worker"}}}, {"limits": {"cpu_ms": 99}}):
            with self.subTest(changes=changes), self.assertRaises(Refuse):
                verify_candidate(accepted(), migrated() | changes, NEW, NEW_DATA)

    def harness(self, mode="ok"):
        writes, reads = [], []
        ids = set(BASE_INVENTORY)
        if mode == "extra":
            ids.add(NEW)
        def read(path):
            reads.append(path)
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                rows = [{"id": uid, "created_on": CREATED if uid == NEW else STAGE_WINDOW[0].isoformat()}
                        for uid in sorted(ids)]
                return {"result": rows, "result_info": {"page": 1, "total_count": len(rows)}}
            if path.endswith("?include=modules"):
                uid = path.split("/")[-1].split("?")[0]
                values = {INITIAL_VERSION: fixture(), PREVIOUS: previous(),
                          ACCEPTED_VERSION: accepted(), NEW: migrated()}
                row = values[uid]
                if uid == NEW and mode == "module":
                    row["modules"][0]["content_base64"] = "eA=="
                if uid == NEW and mode == "namespace":
                    row["bindings"][0]["namespace_id"] = "b" * 32
                if uid == NEW and mode == "date":
                    row["created_on"] = STAGE_WINDOW[0].isoformat()
                if uid == ACCEPTED_VERSION and mode == "accepted_drift" and writes:
                    row["limits"] = {"cpu_ms": 99}
                return {"result": row}
            if path.startswith(DEPLOYMENTS):
                row = {"id": ACCEPTED_DEPLOYMENT, "created_on": ACTIVE_WINDOW[0].isoformat(),
                       "source": "api", "strategy": "percentage",
                       "versions": [{"version_id": ACCEPTED_VERSION,
                                     "percentage": 99 if mode == "traffic" and writes else 100}]}
                return {"result": row if path == DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT
                        else {"deployments": [row]}}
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
            self.assertEqual(path, VERSIONS.rstrip("/"))
            self.assertIs(payload["deploy"], False)
            writes.append(payload)
            ids.add(NEW)
            if mode == "uncertain":
                raise RuntimeError("synthetic-secret")
            return {"result": {"id": NEW}}
        def invoke():
            return stage_migration_once(read, create,
                lambda: registered() | ({"url": ""} if mode == "webhook" else {}),
                lambda: mode != "admission", DATA,
                NEW_DATA if mode != "digest" else b"wrong",
                provenance=lambda: (STAGE_WINDOW, ACTIVE_WINDOW))
        return writes, reads, invoke

    def test_exact_three_to_four_inventory_and_one_write(self):
        writes, _, invoke = self.harness()
        result = invoke()
        self.assertEqual(len(writes), 1)
        self.assertEqual(result["status"], "MIGRATION_STAGE_VERIFIED")
        self.assertEqual(result["version"], NEW)
        self.assertIs(result["deployment_authorized"], False)
        self.assertNotIn("a" * 32, str(result))
        with self.assertRaises(Refuse):
            invoke()
        self.assertEqual(len(writes), 1)

    def test_prewrite_refusal(self):
        for mode in ("extra", "admission", "digest", "webhook"):
            with self.subTest(mode=mode):
                writes, reads, invoke = self.harness(mode)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(writes, [])
                if mode in ("admission", "digest"):
                    self.assertEqual(reads, [])

    def test_postwrite_uncertainty_never_retries(self):
        for mode in ("uncertain", "module", "namespace", "date", "accepted_drift", "traffic"):
            with self.subTest(mode=mode):
                writes, _, invoke = self.harness(mode)
                with self.assertRaisesRegex(Refuse, "MIGRATION_STAGE_REVIEW_REQUIRED") as error:
                    invoke()
                self.assertNotIn("synthetic-secret", str(error.exception))
                self.assertEqual(len(writes), 1)
                with self.assertRaises(Refuse):
                    invoke()
                self.assertEqual(len(writes), 1)


if __name__ == "__main__":
    unittest.main()
