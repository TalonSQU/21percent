import hashlib
import tempfile
import unittest
from pathlib import Path
from maximus_deploy import Refuse
from maximus_release_bundle import verify_bundle

DATA = b"export default {};"
DIGEST = hashlib.sha256(DATA).hexdigest()


class ReleaseBundle(unittest.TestCase):
    def test_exact_single_module_for_both_first_release_versions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "worker.js").write_bytes(DATA)
            (root / "worker.js.map").write_text("{}")
            for version, status in (("0.1.99", "REVIEWED_CLOUD_MODULE_MATCH"),
                                    ("0.2.0", "REVIEWED_CANDIDATE_MODULE_MATCH")):
                self.assertEqual(verify_bundle(root, version, expected=DIGEST), status)

    def test_changed_module_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "worker.js").write_bytes(DATA + b"\n")
            with self.assertRaisesRegex(Refuse, "RELEASE_BUNDLE_DIGEST_MISMATCH"):
                verify_bundle(root, "0.2.0", expected=DIGEST)

    def test_missing_extra_or_symlink_module_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(Refuse):
                verify_bundle(root, "0.2.0", expected=DIGEST)
            (root / "worker.js").write_bytes(DATA)
            (root / "extra.mjs").write_bytes(DATA)
            with self.assertRaises(Refuse):
                verify_bundle(root, "0.2.0", expected=DIGEST)
            (root / "extra.mjs").unlink()
            (root / "worker.js").unlink()
            target = root / "data.bin"
            target.write_bytes(DATA)
            (root / "worker.js").symlink_to(target)
            with self.assertRaises(Refuse):
                verify_bundle(root, "0.2.0", expected=DIGEST)

    def test_later_versions_do_not_claim_first_cloud_equivalence(self):
        self.assertEqual(verify_bundle("/not-used", "0.2.1"),
                         "NOT_FIRST_CLOUD_RELEASE")


if __name__ == "__main__":
    unittest.main()
