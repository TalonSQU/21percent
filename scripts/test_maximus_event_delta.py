import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from maximus_content_scope import CONTENT, EVENTS, PROTECTED, ScopeError
from maximus_module_migration import COMMAND, SCHEDULE, OLD_IMPORT, NEW_IMPORT, START, END
from maximus_event_delta import screen_event_delta, event_delta_evidence, release_profile

BEFORE = b'[{"id":"fixture","status":"planned"}]\n'
AFTER = b'[{"id":"fixture","status":"held"}]\n'


def digest(data):
    return hashlib.sha256(data).hexdigest()


class EventDeltaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.command("init", "-q")
        self.command("config", "user.name", "Offline fixture")
        self.command("config", "user.email", "fixture@example.invalid")
        self.command("config", "core.autocrlf", "false")
        for path in PROTECTED:
            self.write(path, b"unchanged\n")
        self.write(COMMAND, OLD_IMPORT)
        self.write(CONTENT, b"version\n" + START + b"\nlogic\n" + END)
        self.write(EVENTS, BEFORE)
        origin = self.commit("historical")
        self.addCleanup(patch.stopall)
        patch("maximus_module_migration.BASELINE", origin).start()
        self.write(COMMAND, NEW_IMPORT)
        self.write(SCHEDULE, START + b"\nlogic\n")
        self.base = self.commit("migration")
        self.write(EVENTS, AFTER)
        self.target = self.commit("event delta")

    def command(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], timeout=30)

    def write(self, name, data):
        file = self.repo / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def commit(self, title):
        self.command("add", "-A")
        self.command("commit", "-qm", title)
        return self.command("rev-parse", "HEAD").decode().strip()

    def screen(self, target=None, expected=None):
        return screen_event_delta(self.base, target or self.target,
                                  digest(AFTER) if expected is None else expected, self.command)

    def test_exact_content_delta_does_not_authorize(self):
        result = self.screen()
        self.assertEqual(result["status"], "EVENT_DELTA_SOURCE_SCREENED")
        self.assertEqual(result["candidate_events_sha256"], digest(AFTER))
        self.assertFalse(result["owner_provenance_verified"])
        self.assertFalse(result["registry_semantics_verified"])
        self.assertFalse(result["deployment_authorized"])

    def test_refuse_wrong_digest_and_invalid_commits(self):
        for bad in ("", "f"*64, "Z"*64):
            with self.subTest(bad=bad), self.assertRaises(ScopeError):
                self.screen(expected=bad)
        with self.assertRaises(ScopeError):
            self.screen(target=self.base)
        with self.assertRaises(ScopeError):
            self.screen(target="main")
        with self.assertRaises(ScopeError):
            screen_event_delta(self.target, self.base, digest(BEFORE), self.command)

    def test_refuse_changed_worker_inputs(self):
        for path in (*PROTECTED, SCHEDULE):
            with self.subTest(path=path):
                self.command("checkout", "--detach", self.target)
                self.write(path, b"unexpected")
                target = self.commit("unreviewed input")
                with self.assertRaisesRegex(ScopeError, "EVENT_DELTA_PROTECTED_SOURCE_CHANGED"):
                    self.screen(target)

    def test_refuse_invalid_or_cosmetic_registry(self):
        for data in (b'{ }', b'[{ "status": "planned", "id": "fixture"}]',
                     b'[{"id":"fixture","id":"other"}]', b'[{"id":"fixture","x":NaN}]'):
            with self.subTest(data=data):
                self.command("checkout", "--detach", self.base)
                self.write(EVENTS, data)
                target = self.commit("invalid or cosmetic delta")
                with self.assertRaises((ScopeError, ValueError)):
                    self.screen(target, digest(data))

    def test_independent_rebuild_and_reviewed_digest(self):
        dirs = [self.root / name for name in ("old", "new", "repeat")]
        for folder, data in zip(dirs, (b"old", b"new", b"new")):
            folder.mkdir()
            (folder / "worker.js").write_bytes(data)
        with patch("maximus_event_delta.MIGRATION_DIGEST", digest(b"old")), \
             patch("maximus_event_delta.MIGRATION_BYTES", 3):
            run = lambda *paths, **kw: event_delta_evidence(
                self.base, self.target, digest(AFTER), *paths, self.command, **kw)
            result = run(*dirs, expected_candidate=digest(b"new"))
            self.assertTrue(result["candidate_digest_reviewed"])
            self.assertFalse(result["deployment_authorized"])
            self.assertFalse(run(*dirs)["candidate_digest_reviewed"])
            with self.assertRaises(ScopeError):
                run(dirs[0], dirs[1], dirs[1])
            with self.assertRaises(ScopeError):
                run(*dirs, expected_candidate=digest(b"different"))
            (dirs[2] / "worker.js").write_bytes(b"different")
            with self.assertRaises(ScopeError):
                run(*dirs)
            (dirs[2] / "worker.js").write_bytes(b"old")
            (dirs[1] / "worker.js").write_bytes(b"old")
            with self.assertRaises(ScopeError):
                run(*dirs)
        with self.assertRaises(ScopeError):
            event_delta_evidence(self.base, self.target, digest(AFTER), *dirs, self.command)

    def test_release_profile_never_silently_skips_unknown_content_or_code(self):
        folder = self.root / "release-bundle"
        folder.mkdir()
        module = folder / "worker.js"
        module.write_bytes(b"old")
        with patch("maximus_event_delta.RELEASE_BASE", self.base), \
             patch("maximus_event_delta.RELEASE_BASE_EVENTS", digest(BEFORE)), \
             patch("maximus_event_delta.RELEASE_EVENTS", digest(AFTER)), \
             patch("maximus_event_delta.MIGRATION_DIGEST", digest(b"old")), \
             patch("maximus_event_delta.MIGRATION_BYTES", 3), \
             patch("maximus_event_delta.RELEASE_MODULE", digest(b"new")), \
             patch("maximus_event_delta.RELEASE_BYTES", 3):
            self.assertEqual(release_profile(self.base, folder, self.command), "restored")
            with self.assertRaises(ScopeError):
                release_profile(self.target, folder, self.command)
            module.write_bytes(b"new")
            self.assertEqual(release_profile(self.target, folder, self.command), "event-236")
            with self.assertRaises(ScopeError):
                release_profile(self.base, folder, self.command)
            self.write(EVENTS, b'[{"id":"other","status":"held"}]')
            unknown = self.commit("unknown content")
            with self.assertRaisesRegex(ScopeError, "EVENT_RELEASE_UNREVIEWED_REGISTRY"):
                release_profile(unknown, folder, self.command)
            self.command("checkout", "--detach", self.target)
            self.write(SCHEDULE, b"changed")
            changed = self.commit("unknown code")
            with self.assertRaises(ScopeError):
                release_profile(changed, folder, self.command)



    def test_exact_stage_artifact_preparation(self):
        from contextlib import ExitStack
        from maximus_event_artifact import prepare_pair, read_pair
        from maximus_deploy import Refuse
        dirs = [self.root / name for name in ("old", "new", "repeat")]
        for folder, data in zip(dirs, (b"old", b"new", b"new")):
            folder.mkdir()
            (folder / "worker.js").write_bytes(data)
        pins = {"RELEASE_BASE": self.base, "RELEASE_EVENTS": digest(AFTER),
                "RELEASE_MODULE": digest(b"new"), "RELEASE_BYTES": 3,
                "MIGRATION_DIGEST": digest(b"old"), "MIGRATION_BYTES": 3}
        with ExitStack() as stack:
            for mod in ("maximus_event_delta", "maximus_event_artifact"):
                for key, value in pins.items():
                    stack.enter_context(patch(mod + "." + key, value))
            stack.enter_context(patch("maximus_event_delta.RELEASE_BASE_EVENTS", digest(BEFORE)))
            stack.enter_context(patch("maximus_event_artifact.FILES", {
                "restored-module.bin": (digest(b"old"), 3),
                "event-module.bin": (digest(b"new"), 3)}))
            output = self.root / "artifact"
            self.assertEqual(prepare_pair(self.target, *dirs, output, self.command),
                             (b"old", b"new"))
            self.assertEqual(read_pair(output), (b"old", b"new"))
            with self.assertRaises(FileExistsError):
                prepare_pair(self.target, *dirs, output, self.command)
            with self.assertRaises(Refuse):
                prepare_pair(self.target, *dirs, dirs[0] / "nested", self.command)
            self.assertFalse((dirs[0] / "nested").exists())
            (output / "extra").write_bytes(b"x")
            with self.assertRaises(Refuse):
                read_pair(output)
            (output / "extra").unlink()
            (output / "event-module.bin").write_bytes(b"bad")
            with self.assertRaises(Refuse):
                read_pair(output)
            (dirs[2] / "worker.js").write_bytes(b"bad")
            with self.assertRaises(ScopeError):
                prepare_pair(self.target, *dirs, self.root / "refused", self.command)
            self.assertFalse((self.root / "refused").exists())

if __name__ == "__main__":
    unittest.main()
