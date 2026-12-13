import hashlib
import unittest
from maximus_content_scope import CONTENT, EVENTS, PROTECTED, ScopeError, screen

BASE, TARGET = "a"*40, "b"*40


class ContentScopeTests(unittest.TestCase):
    def setUp(self):
        self.data = {sha: {p: b"protected" for p in PROTECTED} for sha in (BASE, TARGET)}
        self.data[BASE].update({"VERSION": b"0.2.0\n", CONTENT: b"export const VERSION = '0.2.0';\nlogic\n", EVENTS: b"[]"})
        self.data[TARGET].update({"VERSION": b"0.2.2\n", CONTENT: b"export const VERSION = '0.2.2';\nlogic\n", EVENTS: b"[]"})
        self.modes = {}
        self.ancestor = BASE

    def command(self, *args):
        def oid(data):
            return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()
        if args[:2] == ("cat-file", "-t"):
            return b"commit\n"
        if args[0] == "merge-base":
            return self.ancestor.encode() + b"\n"
        if args[:2] == ("ls-tree", "-z"):
            sha, path = args[2], args[4]
            if path not in self.data[sha]:
                return b""
            mode = self.modes.get((sha, path), "100644")
            return f"{mode} blob {oid(self.data[sha][path])}\t{path}\x00".encode()
        if args[:2] == ("cat-file", "blob"):
            return next(data for files in self.data.values() for data in files.values() if oid(data) == args[2])
        raise AssertionError(args)

    def test_version_only(self):
        result = screen(BASE, TARGET, self.command)
        self.assertFalse(result["event_bytes_changed"])
        self.assertFalse(result["deployment_authorized"])

    def test_event_bytes_change_is_only_screened(self):
        self.data[TARGET][EVENTS] = b'[{"id":"fixture"}]'
        self.assertTrue(screen(BASE, TARGET, self.command)["event_bytes_changed"])

    def test_protected_changes(self):
        for path in PROTECTED:
            with self.subTest(path=path):
                self.data[TARGET][path] = b"changed"
                with self.assertRaisesRegex(ScopeError, "PROTECTED_SOURCE_CHANGED"):
                    screen(BASE, TARGET, self.command)
                self.data[TARGET][path] = b"protected"

    def test_mode_or_missing_source(self):
        self.modes[TARGET, EVENTS] = "120000"
        with self.assertRaisesRegex(ScopeError, "SOURCE_ENTRY_INVALID"):
            screen(BASE, TARGET, self.command)
        self.modes.clear()
        del self.data[TARGET][EVENTS]
        with self.assertRaisesRegex(ScopeError, "SOURCE_ENTRY_INVALID"):
            screen(BASE, TARGET, self.command)

    def test_content_logic_and_version(self):
        self.data[TARGET][CONTENT] += b"changed"
        with self.assertRaisesRegex(ScopeError, "CONTENT_LOGIC_CHANGED"):
            screen(BASE, TARGET, self.command)
        self.data[TARGET][CONTENT] = self.data[BASE][CONTENT]
        with self.assertRaisesRegex(ScopeError, "CONTENT_VERSION_MISMATCH"):
            screen(BASE, TARGET, self.command)

    def test_invalid_events_and_ancestry(self):
        self.data[TARGET][EVENTS] = b"{}"
        with self.assertRaisesRegex(ScopeError, "EVENTS_ARRAY_REQUIRED"):
            screen(BASE, TARGET, self.command)
        self.ancestor = TARGET
        with self.assertRaisesRegex(ScopeError, "BASE_NOT_ANCESTOR"):
            screen(BASE, TARGET, self.command)
        with self.assertRaisesRegex(ScopeError, "EXACT_COMMIT_REQUIRED"):
            screen("main", TARGET, self.command)
