import json
from pathlib import Path
import tempfile
import subprocess
import unittest

from resource_inventory import scan, category, tracked_root_violations, tracked_ignore_violations


class ResourceInventoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, name, size):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def test_classification_and_git_exclusion(self):
        self.write("VERSION", 3)
        self.write(".git/objects/dummy", 200)
        self.write("local/private-name.txt", 5)
        self.write("scripts/__pycache__/x.pyc", 7)
        self.write("visual-qa/image.png", 9)
        self.write("unknown.txt", 11)
        report = scan(self.root, {"VERSION"})
        self.assertTrue(report["complete"])
        self.assertEqual(report["categories"], {
            "tracked": {"files": 1, "logical_bytes": 3},
            "local_private": {"files": 1, "logical_bytes": 5},
            "cache": {"files": 1, "logical_bytes": 7},
            "visual_artifacts": {"files": 1, "logical_bytes": 9},
            "other": {"files": 1, "logical_bytes": 11},
        })
        self.assertNotIn("private-name.txt", json.dumps(report))
        self.assertTrue((self.root / "local/private-name.txt").exists())

    def test_root_index_contract(self):
        self.assertEqual(tracked_root_violations({"VERSION", "docs/index.html",
                                                 "reports/summary.md"}), 0)
        self.assertEqual(tracked_root_violations({"docs", "VERSION/child",
                                                 "local/private.txt", "new.zip",
                                                 "unexpected/x", ".env"}), 6)
        self.assertEqual(tracked_root_violations(["new.zip", "new.zip"]), 1)

    def test_tracked_ignore_gate_with_real_git_index(self):
        def run(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        run("init", "--quiet")
        (self.root / ".gitignore").write_text(
            "node_modules/\n*.pyc\n.env.*\n!.env.example\n", encoding="utf-8")
        self.write("scripts/clean.py", 1)
        self.write("docs/.env.example", 1)
        self.write("scripts/node_modules/pkg/data", 1)
        self.write("scripts/__pycache__/x.pyc", 1)
        self.write("docs/.env.private", 1)
        run("add", "--", ".gitignore", "scripts/clean.py", "docs/.env.example")
        self.assertEqual(tracked_ignore_violations(self.root), 0)
        # Deliberately force-add dummy bytes in this disposable fixture only.
        run("add", "-f", "--", "scripts/node_modules/pkg/data",
            "scripts/__pycache__/x.pyc", "docs/.env.private")
        self.assertEqual(tracked_ignore_violations(self.root), 3)
        (self.root / ".git/info/exclude").write_text("scripts/clean.py\n", encoding="utf-8")
        self.assertEqual(tracked_ignore_violations(self.root), 3)

    def test_root_observation_and_privacy(self):
        self.write("VERSION", 3)
        self.write("docs/index.html", 5)
        self.write("local/secret.txt", 7)
        self.write(".env.test", 2)
        self.write("unexpected-private-name.zip", 11)
        self.write("README.md/child", 1)
        report = scan(self.root, {"VERSION", "docs/index.html"})
        self.assertTrue(report["complete"])
        self.assertEqual(report["root_entries"], {"canonical": 2, "local_only": 2,
                                                   "unexpected": 2})
        self.assertNotIn("unexpected-private-name", json.dumps(report))
        self.assertTrue((self.root / "unexpected-private-name.zip").exists())

    def test_root_type_and_local_exception(self):
        self.write("scripts", 1)
        self.write("node_modules", 1)
        self.write(".env.example", 1)
        self.write(".env", 1)
        report = scan(self.root, set())
        self.assertEqual(report["root_entries"], {"canonical": 0, "local_only": 1,
                                                   "unexpected": 3})

    def test_tracked_precedence(self):
        self.assertEqual(category("local/kept.txt", {"local/kept.txt"}), "tracked")

    def test_link_not_followed(self):
        with tempfile.TemporaryDirectory() as external:
            path = Path(external) / "outside.txt"
            path.write_bytes(b"x" * 100)
            try:
                (self.root / "outside").symlink_to(external, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Directory symlinks unavailable")
            report = scan(self.root, set())
            self.assertEqual(report["skipped_links"], 1)
            self.assertEqual(report["root_entries"]["unexpected"], 1)
            self.assertEqual(sum(x["logical_bytes"] for x in report["categories"].values()), 0)
            self.assertEqual(path.stat().st_size, 100)

    def test_bounded_scan(self):
        self.write("one", 1)
        self.write("two", 2)
        report = scan(self.root, set(), max_entries=1)
        self.assertFalse(report["complete"])
        self.assertTrue(report["limit_reached"])
        self.assertEqual(report["entries"], 1)


if __name__ == "__main__":
    unittest.main()
