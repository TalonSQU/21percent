import io
import json
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch, MagicMock
import repository_maintenance as m

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.sha="a"*40
        self.base="b"*40
        self.merge="c"*40
        self.branch={"name":"design/test","commit":{"sha":self.sha},"protected":False}
        self.pr={"number":9,"state":"closed","merged_at":None,
                 "head":{"ref":"design/test","sha":self.sha,"repo":{"full_name":m.REPO}},
                 "base":{"ref":"main","repo":{"full_name":m.REPO}}}
        self.trees={self.merge:("tree",self.base)}
    def verified_run(self, workflow="quality.yml", **changes):
        run = {"id": 123, "head_sha": self.sha, "head_branch": m.DEFAULT,
               "event": "push", "status": "completed", "conclusion": "success",
               "path": ".github/workflows/" + workflow,
               "repository": {"full_name": m.REPO},
               "head_repository": {"full_name": m.REPO}}
        run.update(changes)
        return run

    def test_scoped_success_needs_no_fallback(self):
        with patch.object(m, "api", return_value={"workflow_runs": [self.verified_run()]}) as call:
            self.assertTrue(m.quality_passed(self.sha))
        call.assert_called_once_with("actions/workflows/quality.yml/runs", branch=m.DEFAULT,
                                     event="push", head_sha=self.sha, status="success", per_page=100)

    def test_missing_scoped_run_verified_by_list_and_detail(self):
        for workflow, gate in (("quality.yml", m.quality_passed),
                               ("portal-public.yml", m.public_passed)):
            with self.subTest(workflow=workflow):
                run = self.verified_run(workflow)
                with patch.object(m, "api", side_effect=[{"workflow_runs": []},
                         {"workflow_runs": [run]}, run]) as call:
                    self.assertTrue(gate(self.sha))
                self.assertEqual(call.call_args_list[1].args, ("actions/runs",))
                self.assertEqual(call.call_args_list[2].args, ("actions/runs/123",))

    def test_fallback_rejects_unrelated_or_incomplete_runs(self):
        invalid = [{"id": 0}, {"id": "123"}, {"head_sha": self.base},
                   {"head_branch": "design/test"}, {"event": "pull_request"},
                   {"conclusion": "failure"}, {"status": "in_progress"},
                   {"path": ".github/workflows/portal-public.yml"},
                   {"repository": {"full_name": "other/repo"}},
                   {"head_repository": {"full_name": "other/repo"}},
                   {"head_repository": None}]
        for changes in invalid:
            with self.subTest(changes=changes):
                with patch.object(m, "api", side_effect=[{"workflow_runs": []},
                         {"workflow_runs": [self.verified_run(**changes)]}]) as call:
                    self.assertFalse(m.quality_passed(self.sha))
                self.assertEqual(call.call_count, 2)

    def test_fallback_requires_consistent_direct_readback(self):
        run = self.verified_run()
        for changes in ({"id": 124}, {"head_sha": self.base}, {"status": "queued"},
                        {"conclusion": "failure"}, {"path": ".github/workflows/portal-public.yml"},
                        {"head_repository": None}):
            with self.subTest(changes=changes):
                with patch.object(m, "api", side_effect=[{"workflow_runs": []},
                         {"workflow_runs": [run]}, self.verified_run(**changes)]):
                    self.assertFalse(m.quality_passed(self.sha))

    def test_fallback_fails_closed_when_no_run(self):
        with patch.object(m, "api", return_value={"workflow_runs": []}):
            self.assertFalse(m.quality_passed(self.sha))

    def decide(self, opened=None):
        return m.eligible_branch(self.branch,self.pr,opened or set(),self.trees,
                                 lambda _: "tree",lambda _:self.base)
    def test_identical_squash_tree(self):
        self.assertIn("identical tree",self.decide())
    def test_merged_pr(self):
        self.pr.update(merged_at="time",merge_commit_sha=self.merge)
        self.assertIn("merged PR",self.decide())
    def test_open_pr(self):
        self.assertIsNone(self.decide({"design/test"}))
    def test_protected(self):
        self.branch["protected"]=True
        self.assertIsNone(self.decide())
    def test_main(self):
        self.branch["name"]="main"
        self.pr["head"]["ref"]="main"
        self.assertIsNone(self.decide())
    def test_unknown_prefix(self):
        self.branch["name"]="work"
        self.pr["head"]["ref"]="work"
        self.assertIsNone(self.decide())
    def test_head_changed(self):
        self.branch["commit"]["sha"]="d"*40
        self.assertIsNone(self.decide())
    def test_unmerged_different_tree(self):
        self.trees[self.merge]=("different",self.base)
        self.assertIsNone(self.decide())
    def test_wrong_parent(self):
        self.trees[self.merge]=("tree","e"*40)
        self.assertIsNone(self.decide())
    def test_fork(self):
        self.pr["head"]["repo"]["full_name"]="other/repo"
        self.assertIsNone(self.decide())
    def test_explicit_superseded_branch(self):
        successor={"number":18,"state":"closed","merged_at":"time","merge_commit_sha":self.merge,
                   "head":{"ref":"feature/new","sha":"d"*40,"repo":{"full_name":m.REPO}},
                   "base":{"ref":"main","repo":{"full_name":m.REPO}}}
        with patch.object(m,"SUPERSEDED",{9:("design/test",self.sha,18)}):
            def decide(opened=set(),quality=True,tree="tree"):
                return m.superseded_branch(self.branch,self.pr,opened,self.trees,[successor],
                                           lambda _:tree,lambda _:quality)
            self.assertIn("verified PR #18",decide())
            self.assertIsNone(decide({"design/test"}))
            self.assertIsNone(decide(quality=False))
            self.assertIsNone(decide(tree="different"))
            successor["merged_at"]=None
            self.assertIsNone(decide())
            successor["merged_at"]="time"
            self.branch["commit"]["sha"]="e"*40
            self.assertIsNone(decide())
    def test_reviewed_dependabot_duplicate(self):
        name, sha, replacement = m.SUPERSEDED[98]
        branch = {"name": name, "commit": {"sha": sha}, "protected": False}
        pr = {"number": 98, "state": "closed", "merged_at": None,
              "head": {"ref": name, "sha": sha, "repo": {"full_name": m.REPO}},
              "base": {"ref": "main", "repo": {"full_name": m.REPO}}}
        successor = {"number": replacement, "state": "closed", "merged_at": "time",
                     "merge_commit_sha": self.merge,
                     "head": {"sha": "d" * 40, "repo": {"full_name": m.REPO}},
                     "base": {"ref": "main", "repo": {"full_name": m.REPO}}}
        def decide(opened=(), quality=True, tree="tree"):
            return m.superseded_branch(branch, pr, set(opened), self.trees,
                                       [successor], lambda _: tree, lambda _: quality)
        self.assertIn("verified PR #99", decide())
        self.assertIsNone(decide([name]))
        self.assertIsNone(decide(quality=False))
        self.assertIsNone(decide(tree="different"))
        branch["protected"] = True
        self.assertIsNone(decide())
        branch["protected"] = False
        branch["commit"]["sha"] = "e" * 40
        self.assertIsNone(decide())
        branch["commit"]["sha"] = sha
        pr["head"]["repo"]["full_name"] = "other/repo"
        self.assertIsNone(decide())

    def test_owner_cancelled_exact_head(self):
        with patch.object(m,"CANCELLED_HEADS",{9:self.sha}):
            def decide(opened=set()):
                return m.cancelled_branch(self.branch,self.pr,opened)
            self.assertIn("owner cancelled PR #9",decide())
            self.assertIsNone(decide({"design/test"}))
            self.branch["protected"]=True
            self.assertIsNone(decide())
            self.branch["protected"]=False
            self.branch["commit"]["sha"]="e"*40
            self.assertIsNone(decide())
            self.branch["commit"]["sha"]=self.sha
            self.pr["head"]["repo"]["full_name"]="other/repo"
            self.assertIsNone(decide())
            self.pr["head"]["repo"]["full_name"]=m.REPO
            self.pr["state"]="open"
            self.assertIsNone(decide())
            self.pr["state"]="closed"
            self.pr["merged_at"]="time"
            self.assertIsNone(decide())
            self.pr["merged_at"]=None
            self.pr["number"]=99
            self.assertIsNone(decide())

    def test_archive_qa_requires_exact_reviewed_prless_head(self):
        for name, sha in m.ARCHIVE_QA_HEADS.items():
            branch = {"name": name, "commit": {"sha": sha}, "protected": False}
            self.assertTrue(m.archive_qa_candidate(branch, set(), []))
            self.assertFalse(m.archive_qa_candidate(branch, {name}, []))
            self.assertFalse(m.archive_qa_candidate(branch, set(), [self.pr]))
            self.assertFalse(m.archive_qa_candidate(dict(branch, protected=True), set(), []))
            self.assertFalse(m.archive_qa_candidate(dict(branch, commit={"sha": self.sha}), set(), []))
            self.assertFalse(m.archive_qa_candidate(dict(branch, name="qa/unrelated"), set(), []))

    def test_archive_qa_gate_requires_completed_acceptance_and_exact_ci(self):
        accepted = m.ARCHIVE_QA_ACCEPTED
        with patch.object(m, "api", return_value={"state":"closed", "state_reason":"completed"}) as api, \
                patch.object(m, "quality_passed", return_value=True) as quality, \
                patch.object(m, "public_passed", return_value=True) as public:
            self.assertFalse(m.archive_qa_gate([]))
            api.assert_not_called()
            self.assertTrue(m.archive_qa_gate([accepted]))
            quality.assert_called_once_with(accepted)
            public.assert_called_once_with(accepted)
            self.assertTrue(m.archive_qa_gate([self.merge, accepted]))
            quality.assert_called_with(self.merge)
            public.assert_called_with(self.merge)
            quality.side_effect = lambda sha: sha == accepted
            self.assertFalse(m.archive_qa_gate([self.merge, accepted]))
            quality.side_effect = None
            public.side_effect = lambda sha: sha == accepted
            self.assertFalse(m.archive_qa_gate([self.merge, accepted]))
            public.side_effect = None
            api.return_value = {"state":"open"}
            self.assertFalse(m.archive_qa_gate([accepted]))
            api.return_value = {"state":"closed", "state_reason":"not_planned"}
            self.assertFalse(m.archive_qa_gate([accepted]))
            api.return_value = {"state":"closed", "state_reason":"completed"}
            quality.return_value = False
            self.assertFalse(m.archive_qa_gate([accepted]))
            quality.return_value = True
            public.return_value = False
            self.assertFalse(m.archive_qa_gate([accepted]))

    def test_archive_qa_atomic_leased_push_and_readback(self):
        name, sha = next(iter(m.ARCHIVE_QA_HEADS.items()))
        ref = "refs/heads/" + name
        archive = "refs/tags/archive/" + name
        with patch.object(m, "current_tags", side_effect=[{}, {archive: sha}]), \
                patch.object(m, "push") as push, patch.object(m, "git", return_value=""):
            self.assertEqual(m.archive_qa_head(name, sha), archive)
            push.assert_called_once_with("--atomic", "--force-with-lease="+ref+":"+sha,
                                         "origin", sha+":"+archive, ":"+ref)
        with patch.object(m, "current_tags", return_value={archive: sha}), patch.object(m, "push") as push:
            self.assertIsNone(m.archive_qa_head(name, sha))
            push.assert_not_called()
        with patch.object(m, "current_tags", return_value={archive: self.sha}), patch.object(m, "push") as push:
            with self.assertRaises(RuntimeError):
                m.archive_qa_head(name, sha)
            push.assert_not_called()
        with patch.object(m, "current_tags", side_effect=[{}, {}]), patch.object(m, "push"), \
                patch.object(m, "git", return_value=""):
            with self.assertRaises(RuntimeError):
                m.archive_qa_head(name, sha)
        with patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "push", side_effect=RuntimeError("remote refused")) as push:
            with self.assertRaises(RuntimeError):
                m.archive_qa_head(name, sha)
            push.assert_called_once()
        with patch.object(m, "push") as push:
            with self.assertRaises(ValueError):
                m.archive_qa_head(name, self.sha)
            push.assert_not_called()

    def test_verified_commit_tree(self):
        tree_sha="f"*40
        with patch.object(m,"api",return_value={"sha":self.sha,"tree":{"sha":tree_sha}}) as get:
            self.assertEqual(m.verified_commit_tree(self.sha),tree_sha)
            get.assert_called_once_with("git/commits/"+self.sha)
        with patch.object(m,"api",return_value={"sha":self.base,"tree":{"sha":tree_sha}}):
            with self.assertRaises(RuntimeError):
                m.verified_commit_tree(self.sha)
        with patch.object(m,"api",return_value={"sha":self.sha,"tree":{"sha":"bad"}}):
            with self.assertRaises(RuntimeError):
                m.verified_commit_tree(self.sha)
        with self.assertRaises(RuntimeError):
            m.verified_commit_tree("main")
    def test_tag_states(self):
        ref="refs/tags/v0.0.12"
        self.assertEqual(m.tag_status({}, "0.0.12",self.sha),"missing")
        self.assertEqual(m.tag_status({ref:self.sha}, "0.0.12",self.sha),"ok")
        self.assertEqual(m.tag_status({ref:self.merge,ref+"^{}":self.sha}, "0.0.12",self.sha),"ok")
        self.assertEqual(m.tag_status({ref:self.merge}, "0.0.12",self.sha),"conflict")
    def test_historical_ref_create_only(self):
        ref = "refs/tags/v0.0.93"
        reply = MagicMock()
        reply.status = 201
        reply.read.return_value = json.dumps({
            "ref": ref, "object": {"type": "commit", "sha": self.sha}})
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "current_tags", side_effect=[{}, {ref: self.sha}]), \
                patch.object(m, "urlopen") as post:
            post.return_value.__enter__.return_value = reply
            m.create_historical_ref("0.0.93", self.sha)
            post.assert_called_once()
            request = post.call_args.args[0]
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.full_url, "https://api.github.com/repos/" + m.REPO + "/git/refs")
            self.assertEqual(json.loads(request.data), {"ref": ref, "sha": self.sha})

    def test_historical_ref_existing_and_conflicting(self):
        ref = "refs/tags/v0.0.93"
        with patch.object(m, "urlopen") as post:
            with patch.object(m, "current_tags", return_value={ref: self.sha}):
                m.create_historical_ref("0.0.93", self.sha)
            with patch.object(m, "current_tags", return_value={ref: self.merge}):
                with self.assertRaisesRegex(RuntimeError, "conflict"):
                    m.create_historical_ref("0.0.93", self.sha)
            with self.assertRaises(ValueError):
                m.create_historical_ref("main", self.sha)
            post.assert_not_called()

    def test_get_retry_closes_http_response(self):
        bodies = [io.BytesIO(b"") for _ in range(3)]
        errors = [HTTPError("https://api.github.com", 503, "Unavailable", {}, body)
                  for body in bodies]
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "urlopen", side_effect=errors) as get, \
                patch.object(m.time, "sleep") as sleep:
            with self.assertRaises(HTTPError):
                m.api("branches")
            self.assertEqual(get.call_count, 3)
            self.assertEqual(sleep.call_count, 2)
        self.assertTrue(all(body.closed for body in bodies))

    def test_get_denial_closes_without_retry(self):
        body = io.BytesIO(b"")
        denial = HTTPError("https://api.github.com", 403, "Forbidden", {}, body)
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "urlopen", side_effect=denial) as get, \
                patch.object(m.time, "sleep") as sleep:
            with self.assertRaises(HTTPError):
                m.api("branches")
            get.assert_called_once()
            sleep.assert_not_called()
        self.assertTrue(body.closed)

    def test_historical_ref_permission_rejection_no_retry(self):
        ref = "refs/tags/v0.0.93"
        body = io.BytesIO(b"")
        denial = HTTPError("https://api.github.com", 403, "Forbidden", {}, body)
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "urlopen", side_effect=denial) as post, \
                patch.object(m, "push") as push:
            with self.assertRaises(HTTPError):
                m.create_historical_ref("0.0.93", self.sha)
            post.assert_called_once()
            push.assert_not_called()
        self.assertTrue(body.closed)
        # A lost response is accepted only if an exact ref is observed.
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "current_tags", side_effect=[{}, {ref: self.sha}]), \
                patch.object(m, "urlopen", side_effect=URLError("lost")) as post:
            m.create_historical_ref("0.0.93", self.sha)
            post.assert_called_once()

    def test_historical_ref_wrong_response(self):
        ref = "refs/tags/v0.0.93"
        reply = MagicMock()
        reply.status = 201
        reply.read.return_value = json.dumps({
            "ref": ref, "object": {"type": "commit", "sha": self.merge}})
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "urlopen") as post:
            post.return_value.__enter__.return_value = reply
            with self.assertRaisesRegex(RuntimeError, "Unexpected create-ref response"):
                m.create_historical_ref("0.0.93", self.sha)
            post.assert_called_once()

    def test_version_tag_transport_selection(self):
        ref = "refs/tags/v0.0.93"
        with patch.object(m, "current_tags", side_effect=[{}, {ref: self.sha}]), \
                patch.object(m, "create_historical_ref") as historical, \
                patch.object(m, "push") as push:
            m.create_version_tag("0.0.93", self.sha, self.merge)
            historical.assert_called_once_with("0.0.93", self.sha)
            push.assert_not_called()
        with patch.object(m, "current_tags", side_effect=[{}, {ref: self.sha}]), \
                patch.object(m, "create_historical_ref") as historical, \
                patch.object(m, "push") as push:
            m.create_version_tag("0.0.93", self.sha, self.sha)
            historical.assert_not_called()
            push.assert_called_once_with("origin", self.sha + ":" + ref)

    def test_scoped_run_must_match_workflow_repository_status_and_id(self):
        for changes in ({"id": 0}, {"id": True}, {"path": ".github/workflows/quality.yml"},
                        {"status": "in_progress"}, {"repository": {"full_name": "other/repo"}},
                        {"head_repository": None}, {"head_sha": self.base},
                        {"event": "pull_request"}, {"head_branch": "feature/test"}):
            with self.subTest(changes=changes):
                run = self.verified_run("maximus-runtime.yml", **changes)
                with patch.object(m, "api", side_effect=[{"workflow_runs": [run]},
                         {"workflow_runs": []}]):
                    self.assertFalse(m.runtime_passed(self.sha))

    def test_runtime_accepts_only_exact_main_success_or_verified_fallback(self):
        run = self.verified_run("maximus-runtime.yml")
        with patch.object(m, "api", return_value={"workflow_runs": [run]}) as request:
            self.assertTrue(m.runtime_passed(self.sha))
        request.assert_called_once_with("actions/workflows/maximus-runtime.yml/runs",
                                        branch=m.DEFAULT, event="push", head_sha=self.sha,
                                        status="success", per_page=100)
        with patch.object(m, "api", side_effect=[{"workflow_runs": []},
                         {"workflow_runs": [run]}, run]):
            self.assertTrue(m.runtime_passed(self.sha))

    def test_020_release_gate_preserves_historical_010(self):
        with patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "runtime_passed", return_value=False) as runtime:
            m.require_release_ci("0.1.0", self.sha, self.sha)
            runtime.assert_not_called()
            for version in ("0.2.0", "0.3.0", "1.0.0"):
                with self.assertRaisesRegex(RuntimeError, "exact MAXIMUS runtime"):
                    m.require_release_ci(version, self.sha, self.sha)
            self.assertEqual(runtime.call_count, 3)
        with patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "runtime_passed", return_value=True) as runtime, \
                patch.object(m, "release_020_approved", return_value=True) as approval:
            m.require_release_ci("0.2.0", self.sha, self.sha)
            runtime.assert_called_once_with(self.sha)
            approval.assert_called_once_with(self.sha)

    def test_020_runtime_refusal_prevents_tag_and_release_writes(self):
        with patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "runtime_passed", return_value=False), \
                patch.object(m, "git") as git, patch.object(m, "push") as push, \
                patch.object(m, "urlopen") as post:
            with self.assertRaisesRegex(RuntimeError, "exact MAXIMUS runtime"):
                m.create_version_tag("0.2.0", self.sha, self.sha)
            with self.assertRaisesRegex(RuntimeError, "exact MAXIMUS runtime"):
                m.publish_release("0.2.0", self.sha, self.sha, {"0.2.0": self.sha}, [])
            git.assert_not_called()
            push.assert_not_called()
            post.assert_not_called()

    def release_approval_fixture(self):
        owner = {"id": 21, "login": m.REPO.split("/")[0]}
        run = self.verified_run(m.RELEASE_020_ACCEPTANCE, event="workflow_dispatch",
                                run_attempt=1, actor=owner, triggering_actor=owner)
        job = {"name": "acceptance", "run_id": 123, "head_sha": self.sha,
               "status": "completed", "conclusion": "success",
               "steps": [{"name": m.RELEASE_020_STEP, "status": "completed",
                          "conclusion": "success"}]}
        detail = dict(run)
        def request(path, **kw):
            return {"": {"owner": owner},
                    "actions/workflows/" + m.RELEASE_020_ACCEPTANCE + "/runs": {"workflow_runs": [run]},
                    "actions/runs/123": detail,
                    "actions/runs/123/attempts/1/jobs": {"total_count": 1, "jobs": [job]}}[path]
        return run, detail, job, request

    def test_release_020_requires_exact_owner_dispatch_and_completed_acceptance_step(self):
        _, _, _, request = self.release_approval_fixture()
        self.assertTrue(m.release_020_approved(self.sha, request))
        for changes in ({"head_sha": self.base}, {"event": "push"}, {"run_attempt": 2},
                        {"actor": {"id": 22, "login": "other"}}, {"triggering_actor": None},
                        {"path": ".github/workflows/other.yml"}, {"conclusion": "failure"}):
            _, detail, _, request = self.release_approval_fixture()
            detail.update(changes)
            self.assertFalse(m.release_020_approved(self.sha, request))
        for changes in ({"head_sha": self.base}, {"run_id": 124}, {"name": "other"},
                        {"steps": []}, {"steps": [{"name": m.RELEASE_020_STEP,
                          "status": "completed", "conclusion": "skipped"}]}):
            _, _, job, request = self.release_approval_fixture()
            job.update(changes)
            self.assertFalse(m.release_020_approved(self.sha, request))

    def test_release_020_acceptance_absence_blocks_tag_and_publish_even_with_green_ci(self):
        with patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "runtime_passed", return_value=True), \
                patch.object(m, "release_020_approved", return_value=False), \
                patch.object(m, "git") as git, patch.object(m, "push") as push, \
                patch.object(m, "urlopen") as post:
            with self.assertRaisesRegex(RuntimeError, "independent live and owner acceptance"):
                m.create_version_tag("0.2.0", self.sha, self.sha)
            with self.assertRaisesRegex(RuntimeError, "independent live and owner acceptance"):
                m.publish_release("0.2.0", self.sha, self.sha, {"0.2.0": self.sha}, [])
            git.assert_not_called()
            push.assert_not_called()
            post.assert_not_called()

    def test_release_tag_requires_annotation(self):
        ref = "refs/tags/v0.1.0"
        self.assertTrue(m.is_release_version("0.1.0"))
        self.assertFalse(m.is_release_version("0.0.0"))
        self.assertFalse(m.is_release_version("0.0.99"))
        self.assertEqual(m.tag_status({ref: self.sha}, "0.1.0", self.sha), "conflict")
        refs = {ref: self.merge, ref+"^{}": self.sha}
        self.assertEqual(m.tag_status(refs, "0.1.0", self.sha), "ok")
        obj = {"sha": self.merge, "tag": "v0.1.0", "message": "Релиз 0.1.0",
               "object": {"type": "commit", "sha": self.sha}}
        with patch.object(m, "current_tags", return_value=refs), patch.object(m, "api", return_value=obj):
            self.assertEqual(m.verify_release_tag("0.1.0", self.sha), self.merge)
            obj["message"] = ""
            with self.assertRaises(RuntimeError):
                m.verify_release_tag("0.1.0", self.sha)

    def test_release_tag_create_annotated_only(self):
        ref = "refs/tags/v0.1.0"
        with patch.object(m, "current_tags", side_effect=[{}, {ref: self.merge, ref+"^{}": self.sha}]), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "release_notes"), patch.object(m, "git", return_value="v0.1.0 — Релиз") as git, \
                patch.object(m, "push") as push, patch.object(m, "verify_release_tag") as verify:
            m.create_version_tag("0.1.0", self.sha, self.sha)
            self.assertIn("-a", git.call_args.args)
            self.assertIn(self.sha, git.call_args.args)
            push.assert_called_once_with("origin", ref + ":" + ref)
            verify.assert_called_once_with("0.1.0", self.sha)

    def test_release_tag_refuses_history_and_unverified_public(self):
        with patch.object(m, "current_tags", return_value={}), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=False), \
                patch.object(m, "push") as push, patch.object(m, "git") as git:
            for tip in (self.merge, self.sha):
                with self.assertRaisesRegex(RuntimeError, "exact quality/public"):
                    m.create_version_tag("0.1.0", self.sha, tip)
            push.assert_not_called()
            git.assert_not_called()

    def test_release_notes_preserve_exact_markdown_bytes(self):
        notes = "# 0.2.0\n\nРезультат  \nОграничения  \n"
        with patch.object(m.subprocess, "check_output", return_value=notes.encode("utf-8")) as git:
            self.assertEqual(m.release_notes("0.2.0", self.sha), notes)
        git.assert_called_once_with(["git", "show", self.sha + ":releases/v0.2.0.md"], timeout=90)

    def test_release_post_acknowledgement_is_not_final_readback(self):
        notes = "# 0.2.0\n\nРезультат\nОграничения\n"
        record = {"tag_name": "v0.2.0", "name": "v0.2.0", "body": notes[:-1],
                  "draft": False, "prerelease": False, "published_at": "time", "id": 5}
        refs = {"refs/tags/v0.2.0": self.merge, "refs/tags/v0.2.0^{}": self.sha}
        # Simulated transient POST response. The production response was not captured.
        ack = dict(record, draft=True, published_at=None)
        cases = (
            (ack, record, None),
            (ack, dict(record, id=6), "Release ID changed"),
            (ack, dict(record, body="different"), "body"),
            (ack, dict(record, draft=True, published_at=None), "draft"),
            (dict(ack, tag_name="v0.2.1"), record, "Unexpected release create identity"),
        )
        for acknowledgement, final_record, error in cases:
            with self.subTest(error=error), patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                    patch.object(m, "require_release_ci"), \
                    patch.object(m, "git", return_value=self.sha+"\trefs/heads/main"), \
                    patch.object(m, "current_tags", return_value=refs), \
                    patch.object(m, "verify_release_tag", return_value=self.merge), \
                    patch.object(m, "release_notes", return_value=notes), \
                    patch.object(m, "find_release", side_effect=[None, final_record]), \
                    patch.object(m, "urlopen") as post:
                reply = MagicMock(status=201)
                reply.read.return_value = json.dumps(acknowledgement)
                post.return_value.__enter__.return_value = reply
                if error is None:
                    self.assertEqual(m.publish_release("0.2.0", self.sha, self.sha,
                                                       {"0.2.0": self.sha}, []), (self.merge, 5))
                else:
                    with self.assertRaisesRegex(RuntimeError, error):
                        m.publish_release("0.2.0", self.sha, self.sha, {"0.2.0": self.sha}, [])
                post.assert_called_once()
                self.assertEqual(json.loads(post.call_args.args[0].data)["body"], notes[:-1])

    def test_release_body_readback_preserves_content(self):
        notes = "# 0.2.0\n\nТекст\n"
        record = {"tag_name": "v0.2.0", "name": "v0.2.0", "draft": False,
                  "prerelease": False, "published_at": "time", "id": 5}
        for body in (notes, notes[:-1]):
            with self.subTest(body=body):
                self.assertEqual(m.verify_release_record(dict(record, body=body), "0.2.0", notes), 5)
        for body in (None, notes + "\n", notes.replace("Текст", "Другой текст"),
                     notes.replace("Текст", "Текст "), notes.replace("\n\n", "\n"),
                     notes.replace("\n", "\r\n"), " " + notes):
            with self.subTest(body=body):
                with self.assertRaisesRegex(RuntimeError, "never overwrite"):
                    m.verify_release_record(dict(record, body=body), "0.2.0", notes)
        self.assertFalse(m.release_body_matches("text", "text\n\n"))
        self.assertFalse(m.release_body_matches("text\n", "text"))

    def test_historical_release_uses_exact_tagged_notes_read_only(self):
        notes = "# 0.2.0\n\nРезультат\nОграничения\n"
        record = {"tag_name": "v0.2.0", "name": "v0.2.0", "body": notes[:-1],
                  "draft": False, "prerelease": False, "published_at": "time", "id": 5}
        with patch.object(m, "release_notes", return_value=notes) as read, \
                patch.object(m, "find_release", return_value=record) as lookup, \
                patch.object(m, "urlopen") as post:
            self.assertEqual(m.verify_historical_release("0.2.0", self.sha), 5)
            read.assert_called_once_with("0.2.0", self.sha)
            lookup.assert_called_once_with("0.2.0")
            post.assert_not_called()
        for bad in (None, dict(record, body="different"), dict(record, draft=True)):
            with patch.object(m, "release_notes", return_value=notes), \
                    patch.object(m, "find_release", return_value=bad):
                with self.assertRaisesRegex(RuntimeError, "never overwrite"):
                    m.verify_historical_release("0.2.0", self.sha)

    def test_release_publication_create_once_and_readback(self):
        notes = "# 0.1.0\n\nРезультат\nОграничения"
        record = {"tag_name": "v0.1.0", "name": "v0.1.0", "body": notes,
                  "draft": False, "prerelease": False, "published_at": "time", "id": 5}
        refs = {"refs/tags/v0.1.0": self.merge, "refs/tags/v0.1.0^{}": self.sha}
        plan = {"0.1.0": self.sha}
        reply = MagicMock()
        reply.status = 201
        reply.read.return_value = json.dumps(record)
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "git", return_value=self.sha+"\trefs/heads/main"), \
                patch.object(m, "current_tags", return_value=refs), \
                patch.object(m, "verify_release_tag", return_value=self.merge), \
                patch.object(m, "release_notes", return_value=notes), \
                patch.object(m, "find_release", side_effect=[None, record, record]) as find, \
                patch.object(m, "urlopen") as post:
            post.return_value.__enter__.return_value = reply
            self.assertEqual(m.publish_release("0.1.0", self.sha, self.sha, plan, []), (self.merge, 5))
            self.assertEqual(m.publish_release("0.1.0", self.sha, self.sha, plan, [{"number": 2}]), (self.merge, 5))
            post.assert_called_once()
            self.assertEqual(json.loads(post.call_args.args[0].data)["target_commitish"], self.sha)
            self.assertEqual(find.call_count, 3)

    def test_release_gates_prevent_write(self):
        with patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=False), \
                patch.object(m, "urlopen") as post:
            for commit, opened in ((self.sha, []), (self.sha, [{"number": 1}]), (self.base, [])):
                with self.assertRaises(RuntimeError):
                    m.publish_release("0.1.0", commit, self.sha, {"0.1.0": commit}, opened)
            post.assert_not_called()
        with patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "git", return_value=self.sha+"\trefs/heads/main"), \
                patch.object(m, "current_tags", return_value={}), patch.object(m, "urlopen") as post:
            with self.assertRaisesRegex(RuntimeError, "complete, matching"):
                m.publish_release("0.1.0", self.sha, self.sha, {"0.1.0": self.sha}, [])
            post.assert_not_called()

    def test_new_release_refuses_open_pr_but_verification_is_idempotent(self):
        notes = "# 0.1.0\n\nРезультат\nОграничения"
        refs = {"refs/tags/v0.1.0": self.merge, "refs/tags/v0.1.0^{}": self.sha}
        with patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "git", return_value=self.sha+"\trefs/heads/main"), \
                patch.object(m, "current_tags", return_value=refs), \
                patch.object(m, "verify_release_tag", return_value=self.merge), \
                patch.object(m, "release_notes", return_value=notes), \
                patch.object(m, "find_release", return_value=None), \
                patch.object(m, "urlopen") as post:
            with self.assertRaisesRegex(RuntimeError, "no open PRs"):
                m.publish_release("0.1.0", self.sha, self.sha, {"0.1.0": self.sha}, [{"number": 1}])
            post.assert_not_called()

    def test_release_never_overwrites_or_retries_denial(self):
        notes = "# 0.1.0\n\nРезультат\nОграничения"
        refs = {"refs/tags/v0.1.0": self.merge, "refs/tags/v0.1.0^{}": self.sha}
        body = io.BytesIO(b"")
        denial = HTTPError("https://api.github.com", 403, "Forbidden", {}, body)
        with patch.dict(m.os.environ, {"GH_TOKEN": "fixture"}), \
                patch.object(m, "quality_passed", return_value=True), \
                patch.object(m, "public_passed", return_value=True), \
                patch.object(m, "git", return_value=self.sha+"\trefs/heads/main"), \
                patch.object(m, "current_tags", return_value=refs), \
                patch.object(m, "verify_release_tag", return_value=self.merge), \
                patch.object(m, "release_notes", return_value=notes), \
                patch.object(m, "find_release", side_effect=[{"draft": True}, None, None]), \
                patch.object(m, "urlopen", side_effect=denial) as post:
            with self.assertRaisesRegex(RuntimeError, "never overwrite"):
                m.publish_release("0.1.0", self.sha, self.sha, {"0.1.0": self.sha}, [])
            post.assert_not_called()
            with self.assertRaises(HTTPError):
                m.publish_release("0.1.0", self.sha, self.sha, {"0.1.0": self.sha}, [])
            post.assert_called_once()
        self.assertTrue(body.closed)

    def test_version_plan(self):
        chain=[self.sha,*reversed(list(m.HISTORICAL.values()))]
        versions={sha:v for v,sha in m.HISTORICAL.items()}
        versions[self.sha]="0.0.13"
        root=m.HISTORICAL["0.0.0"]
        del versions[root]
        subject=lambda c: "v0.0.0 — Initial" if c==root else "v0.0.13 — Maintenance"
        self.assertEqual(m.tag_plan(chain,versions.__getitem__,subject)["0.0.13"],self.sha)
        with self.assertRaises(RuntimeError):
            m.tag_plan(chain,versions.__getitem__,lambda _: "wrong subject")
    def test_exact_subject_exception(self):
        chain=[self.sha,*reversed(list(m.HISTORICAL.values()))]
        versions={sha:v for v,sha in m.HISTORICAL.items() if v!="0.0.0"}
        versions[self.sha]="0.0.13"
        root=m.HISTORICAL["0.0.0"]
        subject=lambda c: "v0.0.0 — Initial" if c==root else "0.0.13 — Maintenance"
        with patch.object(m,"SUBJECT_EXCEPTIONS",{"0.0.13":(self.sha,"0.0.13 — Maintenance")}):
            self.assertEqual(m.tag_plan(chain,versions.__getitem__,subject)["0.0.13"],self.sha)
            with self.assertRaises(RuntimeError):
                m.tag_plan(chain,versions.__getitem__,lambda c: "v0.0.0 — Initial" if c==root else "0.0.13 — Other")
        with self.assertRaises(RuntimeError):
            m.tag_plan(chain,versions.__getitem__,subject)
        self.assertEqual(m.SUBJECT_EXCEPTIONS["0.0.31"],("87e8a40987c3fd4767c38c0df57c3d63f715e2d8","0.0.31 — Уточнил блокчейн и токены цифрового рубля"))
    def test_recover_0123_exact_history(self):
        sha = "3ad708414320030069752dd42aafcbed99e3525a"
        self.assertEqual(m.SUBJECT_EXCEPTIONS["0.1.23"], (sha, "Увеличены иллюстрации ARENA, MATRIX и OASIS"))
        chain = m.first_parent_chain(sha)
        subject = lambda c: m.git("show", "-s", "--format=%s", c)
        self.assertEqual(m.tag_plan(chain, m.ver, subject)["0.1.23"], sha)
        with patch.object(m, "SUBJECT_EXCEPTIONS", {"0.0.31": m.SUBJECT_EXCEPTIONS["0.0.31"]}):
            with self.assertRaisesRegex(RuntimeError, r"unique matching subject: 0\.1\.23"):
                m.tag_plan(chain, m.ver, subject)
    def test_recover_0149_exact_history(self):
        sha = "0f8f09a672677e236fee02d1e2fd71a942ece841"
        subject_text = "Усилена иерархия вводной части SIGNAL ROOM"
        self.assertEqual(m.SUBJECT_EXCEPTIONS["0.1.49"], (sha, subject_text))
        chain = m.first_parent_chain(sha)
        subject = lambda c: m.git("show", "-s", "--format=%s", c)
        self.assertEqual(subject(sha), subject_text)
        self.assertEqual(m.tag_plan(chain, m.ver, subject)["0.1.49"], sha)
        exceptions = {k: v for k, v in m.SUBJECT_EXCEPTIONS.items() if k != "0.1.49"}
        for entry in (None, ("f"*40, subject_text), (sha, "Other subject")):
            with self.subTest(entry=entry):
                overrides = dict(exceptions)
                if entry is not None:
                    overrides["0.1.49"] = entry
                with patch.object(m, "SUBJECT_EXCEPTIONS", overrides):
                    with self.assertRaisesRegex(RuntimeError, r"unique matching subject: 0\.1\.49"):
                        m.tag_plan(chain, m.ver, subject)
    def test_root_must_be_exact_initial_commit(self):
        chain=list(reversed(list(m.HISTORICAL.values())))
        versions={sha:v for v,sha in m.HISTORICAL.items() if v!="0.0.0"}
        with self.assertRaises(RuntimeError):
            m.tag_plan(chain+["f"*40],versions.__getitem__,lambda _: "v0.0.0 — Initial")
    def test_later_historical_version_must_match(self):
        chain=list(reversed(list(m.HISTORICAL.values())))
        versions={sha:v for v,sha in m.HISTORICAL.items() if v!="0.0.0"}
        versions[m.HISTORICAL["0.0.1"]]="0.0.99"
        with self.assertRaises(RuntimeError):
            m.tag_plan(chain,versions.__getitem__,lambda _: "v0.0.0 — Initial")
    def test_real_history(self):
        # CI checks real, immutable historical commits too (not only fixtures).
        chain=m.first_parent_chain(m.ANCHOR)
        actual=m.tag_plan(chain,m.ver,lambda c:m.git("show","-s","--format=%s",c))
        self.assertEqual(actual,m.HISTORICAL)
    def test_historical_map_must_match(self):
        with self.assertRaises(RuntimeError):
            m.tag_plan([m.ANCHOR],lambda _: "0.0.12",lambda _: "")

if __name__=="__main__":
    unittest.main()
