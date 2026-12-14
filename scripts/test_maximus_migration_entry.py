import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_migration_entry import checked_bytes, read_pair, prepare, MigrationCloudflare
from maximus_migration_stage import ACCEPTED_VERSION
from maximus_activate import VERSIONS, DEPLOYMENTS

OLD = b"synthetic old bytes"
NEW = b"synthetic new bytes"
FILES = {"accepted-module.bin": (hashlib.sha256(OLD).hexdigest(), len(OLD)),
         "migration-module.bin": (hashlib.sha256(NEW).hexdigest(), len(NEW))}


class MigrationEntry(unittest.TestCase):
    def test_exact_artifact_and_no_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch("maximus_migration_entry.FILES", FILES):
            root = Path(tmp)
            (root / "accepted-module.bin").write_bytes(OLD)
            (root / "migration-module.bin").write_bytes(NEW)
            self.assertEqual(read_pair(root), (OLD, NEW))
            (root / "extra").write_bytes(b"x")
            with self.assertRaises(Refuse):
                read_pair(root)
            (root / "extra").unlink()
            (root / "migration-module.bin").write_bytes(NEW+b"x")
            with self.assertRaises(Refuse):
                read_pair(root)

    def test_preparation_does_not_overwrite_and_rechecks_copied_bytes(self):
        with tempfile.TemporaryDirectory() as tmp, patch("maximus_migration_entry.FILES", FILES), \
             patch("maximus_migration_entry.ACCEPTED_BYTES", len(OLD)), \
             patch("maximus_migration_entry.MIGRATION_BYTES", len(NEW)), \
             patch("maximus_migration_entry.evidence", return_value={"accepted_module_bytes": len(OLD),
                                                                      "candidate_module_bytes": len(NEW)}):
            root = Path(tmp)
            old, new, repeat = (root / name for name in ("old", "new", "repeat"))
            for path, data in ((old, OLD), (new, NEW), (repeat, NEW)):
                path.mkdir()
                (path / "worker.js").write_bytes(data)
            output = root / "output"
            self.assertEqual(prepare("a"*40, old, new, repeat, output), (OLD, NEW))
            with self.assertRaises(FileExistsError):
                prepare("a"*40, old, new, repeat, output)
            (new / "worker.js").write_bytes(b"bad")
            with self.assertRaises(Refuse):
                prepare("a"*40, old, new, repeat, root / "bad")

    def test_transport_read_allowlist_and_single_create(self):
        target = "42345678-1234-1234-1234-123456789abc"
        cf = MigrationCloudflare("a"*32, "synthetic-token")
        with patch("maximus_stage_transport.Cloudflare.read", return_value={"result": {}}) as get, \
             patch("maximus_stage_transport.StagingCloudflare.create_version",
                   return_value={"result": {"id": target}}) as create:
            cf.read(VERSIONS + ACCEPTED_VERSION + "?include=modules")
            with self.assertRaises(Refuse):
                cf.read(VERSIONS + target + "?include=modules")
            cf.create_version(VERSIONS.rstrip("/"), {"deploy": False})
            cf.read(VERSIONS + target + "?include=modules")
            with self.assertRaises(Refuse):
                cf.create_version(VERSIONS.rstrip("/"), {"deploy": False})
            with self.assertRaises(Refuse):
                cf.read(DEPLOYMENTS)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(create.call_count, 1)


if __name__ == "__main__":
    unittest.main()
