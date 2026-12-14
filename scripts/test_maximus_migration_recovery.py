import unittest
from unittest.mock import patch
from maximus_deploy import Refuse, WORKER
from maximus_activate import DEPLOYMENTS, VERSIONS, APPROVED_URL
from maximus_version_safety import INITIAL_VERSION
from maximus_live_stage import PREVIOUS
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT
from maximus_migration_stage import BASE_INVENTORY
from maximus_migration_recovery import recover_migration
from test_maximus_stage import fixture, DIGEST as OLD_DIGEST
from test_maximus_live_stage import previous, registered, DATA, DIGEST
from test_maximus_live_snapshot import STAGE_WINDOW, ACTIVE_WINDOW
from test_maximus_migration_stage import accepted, migrated, NEW, NEW_DATA, NEW_DIGEST, CREATED

WINDOW = ("2026-12-14T09:29:00Z", "2026-12-14T09:31:00Z")


class MigrationRecovery(unittest.TestCase):
    def setUp(self):
        for module in ("maximus_migration_recovery", "maximus_migration_stage"):
            for name, value in (("CANDIDATE_DIGEST", DIGEST), ("MIGRATION_DIGEST", NEW_DIGEST),
                                ("ACCEPTED_BYTES", len(DATA)), ("MIGRATION_BYTES", len(NEW_DATA))):
                p = patch(module + "." + name, value)
                p.start()
                self.addCleanup(p.stop)
        for name in ("maximus_migration_recovery.INITIAL_DIGEST", "maximus_live_stage.INITIAL_DIGEST"):
            p = patch(name, OLD_DIGEST)
            p.start()
            self.addCleanup(p.stop)

    def harness(self, mode="present"):
        reads = []
        inventory_reads = 0
        def read(path):
            nonlocal inventory_reads
            reads.append(path)
            if path == VERSIONS.rstrip("/") + "?page=1&per_page=20":
                inventory_reads += 1
                ids = set(BASE_INVENTORY)
                if mode != "absent" and not (mode == "drift" and inventory_reads > 1):
                    ids.add(NEW)
                rows = [{"id": uid, "created_on": CREATED if uid == NEW else STAGE_WINDOW[0].isoformat()}
                        for uid in sorted(ids)]
                if mode == "duplicate":
                    rows[-1] = rows[0]
                if mode == "outside":
                    for row in rows:
                        if row["id"] == NEW:
                            row["created_on"] = "2026-12-14T09:32:00Z"
                return {"result": rows, "result_info": {"page": 1, "total_count": len(rows)}}
            if path.endswith("?include=modules"):
                uid = path.split("/")[-1].split("?")[0]
                row = {INITIAL_VERSION: fixture(), PREVIOUS: previous(),
                       ACCEPTED_VERSION: accepted(), NEW: migrated()}[uid]
                if uid == NEW and mode == "module":
                    row["modules"][0]["content_base64"] = "eA=="
                if uid == NEW and mode == "namespace":
                    row["bindings"][0]["namespace_id"] = "b" * 32
                return {"result": row}
            if path.startswith(DEPLOYMENTS):
                row = {"id": ACCEPTED_DEPLOYMENT, "created_on": ACTIVE_WINDOW[0].isoformat(),
                       "source": "api", "strategy": "percentage",
                       "versions": [{"version_id": ACCEPTED_VERSION, "percentage": 99 if mode == "traffic" else 100}]}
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
        def run(window=WINDOW):
            return recover_migration(read, lambda: registered() | ({"url": ""} if mode == "webhook" else {}),
                lambda: mode != "admission", DATA, NEW_DATA if mode != "digest" else b"wrong",
                window, provenance=lambda: (STAGE_WINDOW, ACTIVE_WINDOW))
        return reads, run

    def test_exact_candidate_and_absence_never_authorize_retry(self):
        for mode, status, target in (("present", "STAGED_VERSION_OBSERVED", NEW),
                                      ("absent", "NO_NEW_VERSION_OBSERVED", None)):
            with self.subTest(mode=mode):
                reads, run = self.harness(mode)
                result = run()
                self.assertEqual(result["status"], status)
                self.assertEqual(result["version"], target)
                self.assertFalse(result["retry_authorized"])
                self.assertFalse(result["deployment_authorized"])
                self.assertFalse(result["write_acknowledgement_verified"])
                self.assertNotIn("a" * 32, str(result))
                self.assertEqual(reads.count(VERSIONS.rstrip("/") + "?page=1&per_page=20"), 4)

    def test_refuse_drift_and_invalid_candidate(self):
        for mode in ("duplicate", "outside", "module", "namespace", "traffic", "webhook", "drift"):
            with self.subTest(mode=mode), self.assertRaises(Refuse):
                self.harness(mode)[1]()

    def test_refuse_before_cloud_read(self):
        for mode in ("admission", "digest"):
            reads, run = self.harness(mode)
            with self.assertRaises(Refuse):
                run()
            self.assertEqual(reads, [])
        reads, run = self.harness()
        with self.assertRaises(Refuse):
            run(("2026-12-14T09:31:00Z", "2026-12-14T09:29:00Z"))
        self.assertEqual(reads, [])


if __name__ == "__main__":
    unittest.main()
