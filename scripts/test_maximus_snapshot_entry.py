import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from maximus_deploy import Refuse, REPO, WORKER
from maximus_snapshot_entry import (admit, verify_environment, read_path, prepare, read_module,
    ACCEPTED_SHA, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, WORKFLOW, ENVIRONMENT,
    CONFIRMATION, VERSION, VERSIONS, DEPLOYMENTS)
from maximus_content_scope import ScopeError

HEAD = "a" * 40
TAG = "b" * 40
OWNER = {"id": 123, "login": REPO.split("/")[0]}
ENV = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main",
       "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": HEAD, "GITHUB_WORKFLOW_SHA": HEAD,
       "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main",
       "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "7", "EXPECTED_SHA": HEAD,
       "SNAPSHOT_CONFIRMATION": CONFIRMATION}


def fixture():
    path = "environments/" + ENVIRONMENT
    responses = {"": {"owner": OWNER.copy()},
        "actions/workflows/" + WORKFLOW: {"id": 8, "state": "active", "path": ".github/workflows/" + WORKFLOW},
        "actions/runs/7": {"id": 7, "workflow_id": 8, "head_sha": HEAD, "head_branch": "main",
            "event": "workflow_dispatch", "path": ".github/workflows/" + WORKFLOW, "run_attempt": 1,
            "run_number": 2, "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
            "actor": OWNER.copy(), "triggering_actor": OWNER.copy(), "status": "in_progress", "conclusion": None},
        path: {"name": ENVIRONMENT,
            "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
            "protection_rules": [{"type": "required_reviewers", "prevent_self_review": False,
                                   "reviewers": [{"type": "User", "reviewer": OWNER.copy()}]}]},
        path + "/deployment-branch-policies": {"total_count": 1, "branch_policies": [{"name": "main", "type": "branch"}]},
        "git/ref/tags/v0.2.0": {"object": {"type": "tag", "sha": TAG}},
        "git/tags/" + TAG: {"sha": TAG, "tag": "v0.2.0", "object": {"type": "commit", "sha": ACCEPTED_SHA}},
        "git/ref/tags/v" + VERSION: {"object": {"type": "commit", "sha": HEAD}},
        "branches/main": {"commit": {"sha": HEAD}}}
    commands = {("rev-parse", "HEAD"): HEAD, ("rev-list", "--first-parent", HEAD): HEAD + "\n" + ACCEPTED_SHA,
                ("show", ACCEPTED_SHA + ":VERSION"): "0.2.0"}
    return responses, commands


class SnapshotEntry(unittest.TestCase):
    def invoke(self, env=ENV, mutate=None, ci=lambda *args: [11, 12, 13], version=VERSION):
        responses, commands = fixture()
        if mutate:
            mutate(responses, commands)
        return admit(env, request=lambda p, **kw: responses[p], command=lambda *a: commands[a],
                     version=version, ci=ci)

    def test_owner_dispatch_main_and_exact_tag(self):
        self.assertTrue(self.invoke())
        for key in ENV:
            with self.subTest(key=key), self.assertRaises(Refuse):
                self.invoke(ENV | {key: ""})
        with self.assertRaises(Refuse):
            self.invoke(version="0.2.8")
        with self.assertRaises(Refuse):
            self.invoke(ci=lambda *args: [11, 12, True])

    def test_refuse_moved_source_or_actor(self):
        for path, key, wrong in (("actions/runs/7", "triggering_actor", {"id": 999, "login": OWNER["login"]}),
            ("actions/runs/7", "run_attempt", 2), ("actions/runs/7", "status", "completed"),
            ("actions/workflows/" + WORKFLOW, "state", "disabled_manually"),
            ("git/ref/tags/v0.2.0", "object", {"type": "commit", "sha": ACCEPTED_SHA}),
            ("git/tags/" + TAG, "object", {"type": "commit", "sha": HEAD}),
            ("git/ref/tags/v" + VERSION, "object", {"type": "commit", "sha": TAG}),
            ("branches/main", "commit", {"sha": TAG})):
            with self.subTest(path=path, key=key), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r, c: r[path].update({key: wrong}))
        with self.assertRaises(Refuse):
            self.invoke(mutate=lambda r, c: c.update({("rev-list", "--first-parent", HEAD): HEAD}))

    def test_environment_requires_only_main_and_owner_reviewer(self):
        path = "environments/" + ENVIRONMENT
        for changes in ({"deployment_branch_policy": None}, {"protection_rules": []},
                        {"protection_rules": [{"type": "required_reviewers", "prevent_self_review": True,
                                              "reviewers": [{"type": "User", "reviewer": OWNER}]}]}):
            with self.subTest(changes=changes), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r, c: r[path].update(changes))
        for rows in ([{"name": "*", "type": "branch"}], [{"name": "main", "type": "tag"}],
                     [{"name": "main", "type": "branch"}, {"name": "release/*", "type": "branch"}]):
            with self.subTest(rows=rows), self.assertRaises(Refuse):
                self.invoke(mutate=lambda r, c: r[path + "/deployment-branch-policies"].update(
                    total_count=len(rows), branch_policies=rows))
        self.assertTrue(verify_environment(OWNER, lambda p, **kw: fixture()[0][p]))

    def test_exact_read_paths_only(self):
        for p in (DEPLOYMENTS + "?per_page=1", DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT,
                  VERSIONS.rstrip("/") + "/" + ACCEPTED_VERSION + "?include=modules",
                  "workers?page=100&per_page=100&order_by=name&order=asc",
                  "scripts/" + WORKER + "/settings", "subdomain"):
            self.assertEqual(read_path(p), p)
        for p in ("https://example.com", "../secrets", "scripts/" + WORKER + "/secrets",
                  "workers?page=101&per_page=100&order_by=name&order=asc",
                  DEPLOYMENTS, VERSIONS.rstrip("/"), "scripts/other/settings"):
            with self.subTest(path=p), self.assertRaises(Refuse):
                read_path(p)

    def test_artifact_only_exact_bytes_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            bundle.mkdir()
            source = bundle / "worker.js"
            data = b"synthetic bundle"
            source.write_bytes(data)
            output = root / "accepted-module.bin"
            with patch("maximus_snapshot_entry.ACCEPTED_BYTES", len(data)), \
                 patch("maximus_snapshot_entry.CANDIDATE_DIGEST", hashlib.sha256(data).hexdigest()), \
                 patch("maximus_live_entry.CANDIDATE_DIGEST", hashlib.sha256(data).hexdigest()):
                prepare(bundle, output)
                self.assertEqual(read_module(output), data)
                with self.assertRaises(FileExistsError):
                    prepare(bundle, output)
                output.write_bytes(data + b"x")
                with self.assertRaises(Refuse):
                    read_module(output)
                source.write_bytes(b"changed")
                with self.assertRaises(Refuse):
                    prepare(bundle, root / "other.bin")
                source.write_bytes(data)
                (bundle / "unexpected.wasm").write_bytes(b"x")
                with self.assertRaises(ScopeError):
                    prepare(bundle, root / "other.bin")


if __name__ == "__main__":
    unittest.main()
