import copy
import hashlib
import io
import json
import unittest
import zipfile
from datetime import datetime, timezone
from event_outcome_source import read_archive, verify_source, MAX_DRAFT, REPO, WORKFLOW

OLD, CURRENT = "a"*40, "b"*40
OWNER = {"login": "TalonSQU", "id": 123}
T = "2026-12-14T09:29:15Z"
NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def archive(data, name="draft.json", extra=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, data)
        if extra:
            z.writestr("extra", b"x")
    return buf.getvalue()


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SourceTests(unittest.TestCase):
    def setUp(self):
        issue = {"number": 236, "state": "open", "author_association": "OWNER",
                 "repository_url": "https://api.github.com/repos/" + REPO,
                 "user": OWNER, "title": "[ИТОГ] Синтетика", "body": "fixture", "updated_at": T}
        self.draft = {"schema": 1, "state": "DRAFT", "kind": "event-outcome",
                      "source": {"repository": REPO, "issue": 236, "author": OWNER["login"],
                          "authorId": OWNER["id"], "title": issue["title"], "updatedAt": T,
                          "sha256": digest(b"fixture"), "baseSha": OLD}}
        self.raw = json.dumps(self.draft).encode()
        self.data = archive(self.raw)
        self.receipt = {"issue": 236, "run": 5, "artifact": 7, "sha256": digest(self.data), "base_sha": OLD}
        steps = [{"name": n, "conclusion": c, "started_at": T, "completed_at": T} for n,c in (
            ("Checkout trusted default branch", "success"), ("Validate owner announcement and prepare draft", "skipped"),
            ("Validate owner outcome and prepare draft", "success"), ("Preserve validated draft", "success"))]
        self.responses = {"": {"full_name": REPO, "id": 42, "owner": OWNER},
            "branches/main": {"commit": {"sha": CURRENT}}, "issues/236": issue,
            "actions/workflows/event-draft.yml": {"id": 8, "state": "active", "path": WORKFLOW},
            "actions/runs/5": {"id": 5, "workflow_id": 8, "path": WORKFLOW, "head_branch": "main",
                "head_sha": OLD, "event": "issues", "run_attempt": 1, "status": "completed",
                "conclusion": "success", "actor": OWNER, "triggering_actor": OWNER,
                "repository": {"id": 42}, "head_repository": {"id": 42}, "created_at": T, "updated_at": T},
            "actions/runs/5/jobs": {"total_count": 1, "jobs": [{"id": 6, "name": "prepare", "run_id": 5,
                "head_sha": OLD, "status": "completed", "conclusion": "success", "steps": steps}]},
            "actions/runs/5/artifacts": {"total_count": 1, "artifacts": [{"id": 7,
                "name": "club-event-draft-236", "size_in_bytes": len(self.data), "digest": "sha256:"+digest(self.data),
                "expired": False, "created_at": T, "expires_at": "2026-12-21T09:29:15Z",
                "workflow_run": {"id": 5, "repository_id": 42, "head_repository_id": 42,
                    "head_branch": "main", "head_sha": OLD}}]}}
    def request(self, path, **params):
        return copy.deepcopy(self.responses[path])
    def check(self, request=None):
        return verify_source(self.data, self.receipt, CURRENT, request or self.request, NOW)
    def test_exact_source(self):
        result = self.check()
        self.assertEqual(result["draft"], self.draft)
        self.assertEqual(result["evidence"]["status"], "OUTCOME_SOURCE_CHECKED")
        self.assertFalse(result["evidence"]["publication_authorized"])
        self.assertFalse(result["evidence"]["deployment_authorized"])
    def test_archive_refusals(self):
        for data in (archive(self.raw, "../draft.json"), archive(self.raw, extra=True),
                     archive(b"x"*(MAX_DRAFT+1)), archive(b'{"schema":1,"schema":1}')):
            with self.subTest(data=len(data)), self.assertRaises(ValueError):
                read_archive(data, digest(data))
        with self.assertRaises(ValueError):
            read_archive(self.data, "0"*64)
    def test_wrong_observation(self):
        for path, key, value in (
            ("branches/main", "commit", {"sha": OLD}), ("issues/236", "body", "changed"),
            ("issues/236", "state", "closed"), ("actions/runs/5", "run_attempt", 2),
            ("actions/runs/5", "head_sha", CURRENT), ("actions/runs/5", "event", "workflow_dispatch"),
            ("actions/runs/5", "triggering_actor", {"id": 7, "login": "other"}),
            ("actions/runs/5/jobs", "total_count", 2), ("actions/runs/5/artifacts", "total_count", 2)):
            with self.subTest(path=path,key=key):
                original = self.responses[path][key]
                self.responses[path][key] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.responses[path][key] = original
    def test_artifact_and_step_refusal(self):
        artifact = self.responses["actions/runs/5/artifacts"]["artifacts"][0]
        for key,value in (("id", 99),("expired", True),("digest", "sha256:"+"0"*64),
                          ("expires_at", "2026-12-14T09:29:16Z"),("created_at", "2026-12-14T09:29:16Z")):
            with self.subTest(key=key):
                original=artifact[key]
                artifact[key]=value
                with self.assertRaises(ValueError):
                    self.check()
                artifact[key]=original
        self.responses["actions/runs/5/jobs"]["jobs"][0]["steps"][2]["conclusion"]="failure"
        with self.assertRaises(ValueError):
            self.check()
    def test_boundary_changes_during_readback(self):
        count=0
        def request(path, **params):
            nonlocal count
            result=self.request(path, **params)
            if path=="issues/236":
                count+=1
                if count==2:
                    result["updated_at"]="2026-12-14T09:29:16Z"
            return result
        with self.assertRaises(ValueError):
            self.check(request)
