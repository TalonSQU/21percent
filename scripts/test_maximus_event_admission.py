import unittest
from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import patch
from maximus_deploy import Refuse, REPO
import maximus_event_admission as a
from test_maximus_migration_admission import fixture, owner_run_fixture, RID, OWNER, ENV_ID

HEAD = "a"*40
WID = 123456
VERSION = "0.2.29"
NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)
PATH = "actions/runs/" + str(RID)
HISTORY = "actions/workflows/" + str(WID) + "/runs"
ENV = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main",
       "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": HEAD, "GITHUB_WORKFLOW_SHA": HEAD,
       "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/" + a.WORKFLOW + "@refs/heads/main",
       "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_NUMBER": "1", "GITHUB_RUN_ID": str(RID),
       "EXPECTED_SHA": HEAD, "EVENT_CONFIRMATION": a.CONFIRMATION, "GH_TOKEN": "fixture"}


class EventAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.r = fixture()
        if isinstance(self.r, tuple):
            self.r = self.r[0]
        self.r["actions/workflows/" + a.WORKFLOW] = {
            "id": WID, "state": "active", "path": ".github/workflows/" + a.WORKFLOW}
        self.r[PATH] = owner_run_fixture(RID, HEAD, a.WORKFLOW, WID)
        self.r[HISTORY] = {"total_count": 1, "workflow_runs": [{"id": RID}]}
        self.r["git/ref/tags/v" + VERSION] = {"object": {"type": "commit", "sha": HEAD}}
        self.r["git/ref/tags/v" + a.PREPARED_VERSION] = {
            "object": {"type": "commit", "sha": a.PREPARED_BASE}}
        self.r["issues/236"] = {"number": 236, "state": "open", "author_association": "OWNER",
            "repository_url": "https://api.github.com/repos/" + REPO, "user": OWNER.copy(),
            "title": "[ИТОГ] Лекция 13 декабря", "updated_at": a.SOURCE_UPDATED, "body": "fixture"}
        self.r["actions/runs/" + str(a.SOURCE_RECEIPT["run"])] = {
            "id": a.SOURCE_RECEIPT["run"], "head_sha": a.SOURCE_RECEIPT["base_sha"],
            "event": "issues", "run_attempt": 1, "status": "completed", "conclusion": "success"}
        self.r["actions/runs/" + str(a.SOURCE_RECEIPT["run"]) + "/artifacts"] = {
            "total_count": 1, "artifacts": [{"id": a.SOURCE_RECEIPT["artifact"],
                "name": "club-event-draft-236", "size_in_bytes": 685,
                "digest": "sha256:" + a.SOURCE_RECEIPT["sha256"], "expired": False,
                "expires_at": a.SOURCE_EXPIRES}]}
        self.env = ENV.copy()
        p = patch.object(a, "SOURCE_BODY", a.digest(b"fixture"))
        p.start()
        self.addCleanup(p.stop)
        self.origin_calls = []
        self.download_calls = []
        self.source_calls = []

    def request(self, path, **params):
        return deepcopy(self.r[path])

    def command(self, *args):
        return {("rev-parse", "HEAD"): HEAD, ("show", HEAD + ":VERSION"): VERSION}[args]

    def origin(self, sha, run, request, command):
        self.origin_calls.append(run)
        return {"status": "EVENT_U06_ORIGIN_VERIFIED", "historical_workflow_verified": True,
                "deployment_authorized": False}

    def download(self, receipt, token):
        self.download_calls.append(receipt)
        return b"fixture"

    def source(self, sha, version, data, request):
        self.source_calls.append((sha, version, data))
        return True

    def invoke(self, *, approved=True, clock=lambda: NOW, ci=lambda *args: [1, 2, 3]):
        return a.admission(self.env, approved=approved, request=self.request,
            command=self.command, ci=ci, origin=self.origin, source=self.source,
            download=self.download, checkout=lambda _: None, clock=clock)

    def test_exact_gate_and_repeated_boundary(self):
        bound = self.invoke()
        self.assertTrue(bound())
        self.assertTrue(bound())
        self.assertEqual(self.origin_calls, [a.U06_RUN])
        self.assertEqual(len(self.download_calls), 1)
        self.assertEqual(self.source_calls, [(HEAD, VERSION, b"fixture")])
        self.r["issues/236"]["body"] = "changed"
        with self.assertRaises(Refuse):
            bound()

    def test_no_approval_no_stage(self):
        self.r[PATH + "/approvals"] = []
        self.assertTrue(self.invoke(approved=False)())
        self.download_calls.clear()
        with self.assertRaises(Refuse):
            self.invoke()
        self.assertEqual(self.download_calls, [])

    def test_context_history_and_expiry_refuse_before_download(self):
        for key in ("GITHUB_RUN_ATTEMPT", "GITHUB_RUN_NUMBER", "EXPECTED_SHA",
                    "EVENT_CONFIRMATION", "GITHUB_WORKFLOW_SHA"):
            old = self.env[key]
            self.env[key] = "bad"
            with self.assertRaises(Refuse):
                self.invoke()
            self.env[key] = old
        with self.assertRaises(Refuse):
            self.invoke(clock=lambda: a.stamp(a.SOURCE_EXPIRES))
        self.r[HISTORY]["total_count"] = 2
        with self.assertRaises(Refuse):
            self.invoke()
        self.assertEqual(self.download_calls, [])

    def test_invalid_ci_and_tag_refuse(self):
        with self.assertRaises(Refuse):
            self.invoke(ci=lambda *args: [1, 1, 1])
        self.r["git/ref/tags/v" + VERSION]["object"]["sha"] = "b"*40
        with self.assertRaises(Refuse):
            self.invoke()
        self.assertEqual(self.download_calls, [])

    def test_expired_or_missing_artifact_after_gate(self):
        bound = self.invoke()
        path = "actions/runs/" + str(a.SOURCE_RECEIPT["run"]) + "/artifacts"
        self.r[path]["artifacts"][0]["expired"] = True
        with self.assertRaises(Refuse):
            bound()


class PublishedSourceTests(unittest.TestCase):
    def test_wrong_git_target_refuses_before_source_verification(self):
        def forbidden(*args):
            self.fail("source verification must not run")
        with self.assertRaises(Refuse):
            a.verify_published_source(HEAD, "0.2.27", b"fixture", verifier=forbidden)
        with self.assertRaises(Refuse):
            a.verify_published_source(HEAD, VERSION, b"fixture",
                command=lambda *args: b"bad", verifier=forbidden)

    def test_exact_generated_bytes_and_refusals(self):
        from contextlib import ExitStack
        registry = '[{"status":"held"}]\n'
        html = '<p>0.2.27 0.2.27 0.2.27</p>\n'
        content = b"0.2.27 0.2.27\n"
        source = {"draft": {"source": {"baseSha": a.SOURCE_RECEIPT["base_sha"]}},
                  "issue": {"number": 236, "state": "open", "repository_url": "fixture",
                            "author_association": "OWNER", "user": OWNER.copy(),
                            "title": "fixture", "updated_at": a.SOURCE_UPDATED, "body": "fixture"},
                  "config": {"repository": REPO, "owner": OWNER.copy(), "baseSha": HEAD},
                  "evidence": {"source_sha256": a.SOURCE_BODY, "current_sha": HEAD,
                               "publication_authorized": False, "deployment_authorized": False}}
        common = {"sourceIssue": 236, "sourceSha256": a.SOURCE_BODY,
                  "publicationAuthorized": False, "deploymentAuthorized": False}
        result = {"draft": {"source": {"baseSha": a.PREPARED_BASE}}, "registryText": registry,
                  "index": html, "evidence": {**common, "status": "OUTCOME_PUBLICATION_PREPARED",
                    "baseSha": a.PREPARED_BASE, "candidateEventsSha256": a.digest(registry.encode()),
                    "candidateIndexSha256": a.digest(html.encode())},
                  "refreshEvidence": {**common, "status": "OUTCOME_REFRESH_SCOPE_MATCH",
                    "previousBaseSha": a.SOURCE_RECEIPT["base_sha"], "currentBaseSha": a.PREPARED_BASE,
                    "originalDraftRevalidated": True}}
        blobs = {(HEAD, "VERSION"): (VERSION+"\n").encode(),
                 (a.PREPARED_BASE, "VERSION"): b"0.2.27\n",
                 (HEAD, "docs/portal/content.mjs"): content.replace(b"0.2.27", VERSION.encode()),
                 (a.PREPARED_BASE, "docs/portal/content.mjs"): content,
                 (HEAD, "docs/portal/events.json"): registry.encode(),
                 (HEAD, "docs/index.html"): html.replace("0.2.27", VERSION).encode()}
        with ExitStack() as stack:
            stack.enter_context(patch.object(a, "blob", side_effect=lambda sha,path,cmd: blobs[sha,path]))
            stack.enter_context(patch.object(a, "entry", return_value="same"))
            stack.enter_context(patch.object(a, "screen_event_delta", return_value={
                "status": "EVENT_DELTA_SOURCE_SCREENED"}))
            stack.enter_context(patch.object(a, "RELEASE_EVENTS", a.digest(registry.encode())))
            stack.enter_context(patch.object(a, "PREPARED_HTML", a.digest(html.encode())))
            def invoke():
                return a.verify_published_source(HEAD, VERSION, b"fixture", request=lambda _: None,
                    command=lambda *args: a.PREPARED_BASE.encode()+b"\n",
                    generator=lambda packet: deepcopy(result),
                    verifier=lambda *args: deepcopy(source))
            self.assertTrue(invoke())
            for key, bad in (((HEAD, "docs/portal/events.json"), b"bad"),
                             ((HEAD, "docs/index.html"), b"bad"),
                             ((HEAD, "docs/portal/content.mjs"), b"bad")):
                original = blobs[key]
                blobs[key] = bad
                with self.assertRaises(Refuse):
                    invoke()
                blobs[key] = original
            result["evidence"]["publicationAuthorized"] = True
            with self.assertRaises(Refuse):
                invoke()


if __name__ == "__main__":
    unittest.main()
