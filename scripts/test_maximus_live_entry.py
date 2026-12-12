import unittest
from maximus_deploy import Refuse, REPO, WORKFLOWS
from maximus_live_entry import BASE, STAGE, CONFIRMATIONS, admit

SHA = "a" * 40


def fixture():
    owner = {"id": 21, "login": REPO.split("/")[0]}
    env = {"EXPECTED_SHA": SHA, "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPO,
           "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "workflow_dispatch",
           "GITHUB_SHA": SHA, "GITHUB_WORKFLOW_SHA": SHA,
           "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/" + STAGE + "@refs/heads/main",
           "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_NUMBER": "1", "GITHUB_RUN_ID": "123",
           "LIVE_CONFIRMATION": CONFIRMATIONS[STAGE]}
    run = {"id": 123, "workflow_id": 456, "run_number": 1, "run_attempt": 1,
           "head_sha": SHA, "head_branch": "main", "event": "workflow_dispatch",
           "path": ".github/workflows/" + STAGE, "status": "in_progress", "conclusion": None,
           "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
           "actor": owner, "triggering_actor": owner}
    responses = {"": {"owner": owner}, "actions/workflows/" + STAGE:
                 {"id": 456, "state": "active", "path": run["path"]},
                 "actions/workflows/456/runs": {"total_count": 1, "workflow_runs": [run]},
                 "actions/runs/123": run, "branches/main": {"commit": {"sha": SHA}},
                 "git/ref/tags/v0.1.99": {"object": {"type": "commit", "sha": BASE,
                  "url": "https://api.github.com/repos/" + REPO + "/git/commits/" + BASE}},
                 "git/matching-refs/tags/v0.2.0": []}
    calls = []
    def request(path, **kw):
        return responses[path]
    def command(*args):
        if args == ("rev-parse", "HEAD"):
            return SHA
        if args[0] == "rev-list":
            return SHA + " " + BASE
        return "100644 blob " + "b" * 40 + "\t" + args[-1]
    def ci(sha, path, req):
        calls.append((sha, path))
        return 1
    def invoke(**kwargs):
        return admit(env, STAGE, **({"request": request, "command": command, "ci": ci,
                                    "version": "0.2.0"} | kwargs))
    return env, responses, calls, command, invoke


class Admission(unittest.TestCase):
    def test_exact_main_owner_first_dispatch_and_all_ci(self):
        _, _, calls, _, invoke = fixture()
        self.assertTrue(invoke())
        self.assertEqual(calls, [(SHA, path) for path in WORKFLOWS])

    def test_context_and_owner_drift_refused(self):
        for key, value in (("GITHUB_RUN_NUMBER", "2"), ("GITHUB_RUN_ATTEMPT", "2"),
                           ("GITHUB_REF", "refs/heads/feature"), ("LIVE_CONFIRMATION", "no"),
                           ("GITHUB_WORKFLOW_SHA", BASE)):
            env, _, _, _, invoke = fixture()
            env[key] = value
            with self.assertRaises(Refuse):
                invoke()
        for key, value in (("actor", {"id": 99, "login": "other"}), ("triggering_actor", None),
                           ("head_sha", BASE), ("run_number", 2), ("status", "completed")):
            _, responses, _, _, invoke = fixture()
            responses["actions/runs/123"][key] = value
            with self.assertRaises(Refuse):
                invoke()

    def test_no_existing_release_tag_or_extra_run(self):
        for path, replacement in (("git/matching-refs/tags/v0.2.0", [{"ref": "refs/tags/v0.2.0"}]),
                                  ("branches/main", {"commit": {"sha": BASE}}),
                                  ("actions/workflows/456/runs", {"total_count": 2, "workflow_runs": []})):
            _, responses, _, _, invoke = fixture()
            responses[path] = replacement
            with self.assertRaises(Refuse):
                invoke()

    def test_protected_source_and_parent_required(self):
        for case in ("parent", "blob"):
            _, _, _, command, invoke = fixture()
            def changed(*args):
                if case == "parent" and args[0] == "rev-list":
                    return SHA + " " + "c" * 40
                if case == "blob" and args[0] == "ls-tree" and args[1] == SHA:
                    return "different"
                return command(*args)
            with self.assertRaises(Refuse):
                invoke(command=changed)


if __name__ == "__main__":
    unittest.main()
