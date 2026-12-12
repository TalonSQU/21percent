import base64
import hashlib
import unittest
from copy import deepcopy
from unittest.mock import patch
from maximus_deploy import Refuse
from maximus_live_stage import (PREVIOUS, PREVIOUS_DEPLOYMENT, VERSIONS, INHERITED,
                                live_payload, verify_live_version, stage_live_once)
from maximus_version_safety import INITIAL_VERSION
from maximus_activate import APPROVED_URL
from test_maximus_stage import fixture, DIGEST as OLD_DIGEST

NEW = "32345678-1234-1234-1234-123456789abc"
DATA = b"export default {fetch(){return new Response('synthetic')}};"
DIGEST = hashlib.sha256(DATA).hexdigest()


def previous():
    return fixture(True) | {"id": PREVIOUS}


def target():
    result = previous() | {"id": NEW}
    result["modules"][0]["content_base64"] = base64.b64encode(DATA).decode()
    return result


def registered():
    return {"identity": True, "url": APPROVED_URL, "has_custom_certificate": False,
            "max_connections": 1, "allowed_updates": ["message"], "pending_update_count": 0}


class LiveStage(unittest.TestCase):
    def setUp(self):
        # Synthetic prior bytes, never substitute real production pins.
        self.pin = patch("maximus_live_stage.INITIAL_DIGEST", OLD_DIGEST)
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_exact_payload_inherits_all_existing_sensitive_bindings_without_values(self):
        payload = live_payload(previous(), DATA, digest=DIGEST)
        self.assertIs(payload["deploy"], False)
        self.assertEqual(payload["bindings"][:3], [
            {"name": name, "type": "inherit", "version_id": PREVIOUS} for name in INHERITED])
        self.assertEqual(payload["bindings"][3], {"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"})
        for key in ("migrations", "exports", "env"):
            self.assertNotIn(key, payload)
        self.assertTrue(verify_live_version(previous(), target(), NEW, DATA, digest=DIGEST))

    def test_wrong_digest_runtime_namespace_binding_or_migration_refused(self):
        with self.assertRaises(Refuse):
            live_payload(previous(), DATA + b"x", digest=DIGEST)
        for changes in ({"migrations": {"new_sqlite_classes": ["Other"]}},
                        {"limits": {"cpu_ms": 20}}, {"compatibility_flags": ["nodejs_compat"]},
                        {"id": PREVIOUS}):
            with self.assertRaises(Refuse):
                verify_live_version(previous(), target() | changes, NEW, DATA, digest=DIGEST)
        for idx, changes in ((0, {"namespace_id": "b" * 32}), (1, {"text": "0"}),
                             (2, {"type": "plain_text"}), (3, {"text": "secret-value"})):
            row = target()
            row["bindings"][idx].update(changes)
            with self.assertRaises(Refuse):
                verify_live_version(previous(), row, NEW, DATA, digest=DIGEST)

    def harness(self, *, admit=lambda: True, telegram=registered, broken=False,
                extra=False, moved=False, uncertain=False):
        calls = []
        ids = [INITIAL_VERSION, PREVIOUS]
        if extra:
            ids.append(NEW)
        def read(path):
            if "?page=" in path:
                return {"result": [{"id": uid} for uid in ids],
                        "result_info": {"page": 1, "total_count": len(ids)}}
            if "?include=modules" in path:
                return {"result": fixture() if INITIAL_VERSION in path else previous() if PREVIOUS in path else
                        target() | ({"limits": {"cpu_ms": 99}} if broken else {})}
            if path.endswith("/settings"):
                return {"result": previous()}
            if path.endswith("/subdomain"):
                return {"result": {"enabled": True, "previews_enabled": False}}
            self.fail("unexpected read")
        def verify(read, version, deployment, *, window):
            self.assertEqual((version, deployment), (PREVIOUS, PREVIOUS_DEPLOYMENT))
            return not (moved and calls)
        def create(path, payload):
            self.assertEqual(path, VERSIONS.rstrip("/"))
            self.assertIs(payload["deploy"], False)
            calls.append(payload)
            ids.append(NEW)
            if uncertain:
                raise RuntimeError("synthetic-secret")
            return {"result": {"id": NEW}}
        def invoke():
            return stage_live_once(read, create, telegram, admit, DATA, digest=DIGEST,
                                   verify_deployment=verify)
        return calls, invoke

    def test_stage_once_verifies_new_module_and_unchanged_live_boundaries(self):
        calls, invoke = self.harness()
        result = invoke()
        self.assertEqual(len(calls), 1)
        self.assertEqual(result, {"status": "STAGED_LIVE_UPDATE_VERIFIED", "version": NEW,
                                 "previous_version": PREVIOUS, "module_sha256": DIGEST,
                                 "active_unchanged": True, "webhook_unchanged": True})

    def test_prewrite_refusal_never_creates(self):
        for kwargs in ({"admit": lambda: False}, {"extra": True},
                       {"telegram": lambda: registered() | {"url": ""}},
                       {"telegram": lambda: registered() | {"last_error_date": 1}},
                       {"telegram": lambda: registered() | {"max_connections": True}}):
            calls, invoke = self.harness(**kwargs)
            with self.assertRaises(Refuse):
                invoke()
            self.assertEqual(calls, [])

    def test_uncertain_or_changed_after_write_never_retries(self):
        for kwargs in ({"broken": True}, {"moved": True}, {"uncertain": True}):
            calls, invoke = self.harness(**kwargs)
            with self.assertRaisesRegex(Refuse, "LIVE_STAGE_REVIEW_REQUIRED") as error:
                invoke()
            self.assertEqual(len(calls), 1)
            self.assertNotIn("synthetic-secret", str(error.exception))
            # New inventory means even a fresh call cannot create a second version.
            with self.assertRaises(Refuse):
                invoke()
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
