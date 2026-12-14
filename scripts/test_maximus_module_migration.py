import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from maximus_content_scope import BASELINE, CONTENT, EVENTS, PROTECTED, ScopeError
from maximus_module_migration import COMMAND, SCHEDULE, OLD_IMPORT, NEW_IMPORT, START, END, source_bridge, bundle_digest, evidence
from maximus_deploy import Refuse

TARGET = "b" * 40


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.data = {sha: {p: b"same" for p in (*PROTECTED, EVENTS)} for sha in (BASELINE, TARGET)}
        self.data[BASELINE][COMMAND] = OLD_IMPORT
        self.data[TARGET][COMMAND] = NEW_IMPORT
        self.data[BASELINE][CONTENT] = b"version\n" + START + b"\nlogic\n" + END
        self.data[TARGET][SCHEDULE] = START + b"\nlogic\n"
        self.modes = {}

    def command(self, *args):
        def oid(data):
            return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()
        if args[:2] == ("cat-file", "-t"):
            return b"commit\n"
        if args[0] == "merge-base":
            return BASELINE.encode() + b"\n"
        if args[:2] == ("ls-tree", "-z"):
            sha, path = args[2], args[4]
            data = self.data[sha][path]
            mode = self.modes.get((sha, path), "100644")
            return f"{mode} blob {oid(data)}\t{path}\x00".encode()
        if args[:2] == ("cat-file", "blob"):
            return next(data for files in self.data.values() for data in files.values() if oid(data) == args[2])
        raise AssertionError(args)

    def test_exact_bridge(self):
        result = source_bridge(TARGET, self.command)
        self.assertEqual(result["status"], "MIGRATION_SOURCE_MATCH")
        self.assertFalse(result["deployment_authorized"])

    def test_logic_or_command_change(self):
        for path in (COMMAND, SCHEDULE):
            with self.subTest(path=path):
                original = self.data[TARGET][path]
                self.data[TARGET][path] += b"x"
                with self.assertRaises(ScopeError):
                    source_bridge(TARGET, self.command)
                self.data[TARGET][path] = original

    def test_protected_inputs_and_mode(self):
        for path in (*PROTECTED, EVENTS):
            if path == COMMAND:
                continue
            with self.subTest(path=path):
                self.data[TARGET][path] = b"changed"
                with self.assertRaises(ScopeError):
                    source_bridge(TARGET, self.command)
                self.data[TARGET][path] = b"same"
        self.modes[TARGET, SCHEDULE] = "120000"
        with self.assertRaises(ScopeError):
            source_bridge(TARGET, self.command)

    def test_bundle_and_reproduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [Path(tmp)/name for name in ("old", "new", "repeat")]
            for d, data in zip(dirs, (b"old", b"new", b"new")):
                d.mkdir()
                (d/"worker.js").write_bytes(data)
            with patch("maximus_module_migration.CANDIDATE_DIGEST", hashlib.sha256(b"old").hexdigest()):
                result = evidence(TARGET, *dirs, self.command)
                self.assertFalse(result["byte_identical"])
                self.assertEqual((result["accepted_module_bytes"], result["candidate_module_bytes"],
                                  result["candidate_repeat_bytes"]), (3, 3, 3))
                self.assertFalse(result["deployment_authorized"])
                with self.assertRaises(ScopeError):
                    evidence(TARGET, dirs[0], dirs[1], dirs[1], self.command)
                (dirs[2]/"worker.js").write_bytes(b"changed")
                with self.assertRaises(ScopeError):
                    evidence(TARGET, *dirs, self.command)
            with self.assertRaises(ScopeError):
                evidence(TARGET, *dirs, self.command)

    def test_reviewed_digest_required_when_supplied(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirs = [Path(tmp)/name for name in ("old", "new", "repeat")]
            for d, data in zip(dirs, (b"old", b"new", b"new")):
                d.mkdir()
                (d/"worker.js").write_bytes(data)
            with patch("maximus_module_migration.CANDIDATE_DIGEST", hashlib.sha256(b"old").hexdigest()):
                expected = hashlib.sha256(b"new").hexdigest()
                self.assertEqual(evidence(TARGET, *dirs, self.command, expected_candidate=expected)
                                 ["candidate_module_sha256"], expected)
                for bad in ("0"*64, "", "Z"*64):
                    with self.subTest(bad=bad), self.assertRaises(ScopeError):
                        evidence(TARGET, *dirs, self.command, expected_candidate=bad)
                for d in dirs[1:]:
                    (d/"worker.js").write_bytes(b"reproducible-but-different")
                with self.assertRaisesRegex(ScopeError, "REVIEWED_CANDIDATE_DIGEST_MISMATCH"):
                    evidence(TARGET, *dirs, self.command, expected_candidate=expected)

    def test_additional_module_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"worker.js").write_bytes(b"test")
            (root/"worker.js.map").write_bytes(b"map")
            self.assertEqual(bundle_digest(root), hashlib.sha256(b"test").hexdigest())
            (root/"extra.wasm").write_bytes(b"x")
            with self.assertRaises(ScopeError):
                bundle_digest(root)
