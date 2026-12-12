import copy
import json
import unittest
from unittest.mock import patch
from io import BytesIO
from email.message import Message
from urllib.error import HTTPError, URLError
from pathlib import Path
from maximus_deploy import (WORKER, REPO, Refuse, check_context, exact_pass,
                            inventory, preflight, active_version, validate_config,
                            public_probe, verify_disabled, NoRedirect, PROBES, PROBE_AGENT,
                            READBACK_WORKFLOW, WORKFLOWS)

SHA = "a" * 40
ENV = {"GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main",
       "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": SHA}

def run(wf="quality.yml", **changes):
    return {"id": 1, "head_sha": SHA, "head_branch": "main", "event": "push",
            "status": "completed", "conclusion": "success",
            "path": ".github/workflows/" + wf, "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO}} | changes

def page(names, total=None, n=1):
    return {"result": [{"name": name} for name in names],
            "result_info": {"page": n, "total_count": len(names) if total is None else total}}

class Guards(unittest.TestCase):
    def test_exact_run_and_independent_readback(self):
        def api(path, **params):
            return run() if path == "actions/runs/1" else {"workflow_runs": [run()]}
        self.assertEqual(exact_pass(SHA, "quality.yml", api), 1)
        for change in ({"head_sha": "b"*40}, {"event": "pull_request"}, {"head_branch": "feature"},
                       {"path": ".github/workflows/other.yml"}, {"conclusion": "failure"},
                       {"head_repository": {"full_name": "fork/repo"}}, {"status": "in_progress"}):
            def bad(path, **params):
                return run(**change) if path == "actions/runs/1" else {"workflow_runs": [run()]}
            with self.assertRaises(Refuse):
                exact_pass(SHA, "quality.yml", bad)

    def test_context_blocks_branch_event_stale_sha_and_wrong_tag(self):
        def never(*args, **kwargs):
            self.fail("unexpected API call")
        for change in ({"GITHUB_REF": "refs/heads/feature"}, {"GITHUB_EVENT_NAME": "pull_request"},
                       {"GITHUB_REPOSITORY": "fork/repo"}, {"GITHUB_SHA": "b"*40}):
            with self.assertRaises(Refuse):
                check_context(SHA, ENV | change, SHA, "0.1.90", never)
        with self.assertRaisesRegex(Refuse, "MAIN_MOVED"):
            check_context(SHA, ENV, SHA, "0.1.90", lambda *_a, **_kw: {"commit": {"sha": "b"*40}})
        def wrong_tag(path, **params):
            return {"commit": {"sha": SHA}} if path == "branches/main" else {"object": {"type": "commit", "sha": "b"*40}}
        with self.assertRaisesRegex(Refuse, "TAG"):
            check_context(SHA, ENV, SHA, "0.1.90", wrong_tag)

    def readback_fixture(self, *, annotated=True):
        tag_sha = "c" * 40
        env = ENV | {"GITHUB_ACTIONS": "true", "GITHUB_WORKFLOW_REF": READBACK_WORKFLOW,
                     "GITHUB_WORKFLOW_SHA": SHA}
        version = "0.2.0" if annotated else "0.1.99"
        tag = {"type": "tag", "sha": tag_sha} if annotated else {"type": "commit", "sha": SHA}
        detail = {"sha": tag_sha, "tag": "v" + version, "message": "Release",
                  "object": {"type": "commit", "sha": SHA}}
        main = {"commit": {"sha": SHA}}
        def request(path, **kw):
            return {"branches/main": main, "git/ref/tags/v" + version: {"object": dict(tag)},
                    "git/tags/" + tag_sha: detail}[path]
        return env, version, tag, detail, main, request

    def test_readback_accepts_exact_annotated_release_and_lightweight_microversion(self):
        for annotated in (True, False):
            env, version, _, _, _, request = self.readback_fixture(annotated=annotated)
            with patch("maximus_deploy.exact_pass", return_value=123) as ci:
                self.assertEqual(check_context(SHA, env, SHA, version, request,
                                               release_readback=True), [123] * len(WORKFLOWS))
                self.assertEqual(ci.call_count, len(WORKFLOWS))

    def test_mutation_gate_still_refuses_annotated_tag(self):
        env, version, _, _, _, request = self.readback_fixture()
        with patch("maximus_deploy.exact_pass") as ci:
            with self.assertRaisesRegex(Refuse, "EXACT_MICROVERSION_TAG_REQUIRED"):
                check_context(SHA, env, SHA, version, request)
            ci.assert_not_called()

    def test_readback_refuses_wrong_workflow_or_tag_object(self):
        for changes in ({"GITHUB_WORKFLOW_REF": "other"}, {"GITHUB_WORKFLOW_SHA": "b" * 40},
                        {"GITHUB_ACTIONS": "false"}):
            env, version, _, _, _, request = self.readback_fixture()
            with self.assertRaisesRegex(Refuse, "TRUSTED_READBACK_WORKFLOW_REQUIRED"):
                check_context(SHA, env | changes, SHA, version, request, release_readback=True)
        for changes in ({"sha": "b" * 40}, {"tag": "v0.1.99"}, {"message": ""},
                        {"object": {"type": "commit", "sha": "b" * 40}},
                        {"object": {"type": "tag", "sha": SHA}}):
            env, version, _, detail, _, request = self.readback_fixture()
            detail.update(changes)
            with patch("maximus_deploy.exact_pass") as ci:
                with self.assertRaisesRegex(Refuse, "EXACT_ANNOTATED_RELEASE_TAG_REQUIRED"):
                    check_context(SHA, env, SHA, version, request, release_readback=True)
                ci.assert_not_called()
        env, version, tag, _, _, request = self.readback_fixture()
        tag.update(type="commit", sha=SHA)
        with self.assertRaisesRegex(Refuse, "EXACT_ANNOTATED_RELEASE_TAG_REQUIRED"):
            check_context(SHA, env, SHA, version, request, release_readback=True)

    def test_readback_refuses_source_move_during_ci(self):
        for moved in ("tag", "main"):
            env, version, tag, _, main, request = self.readback_fixture()
            def changed(*args):
                if moved == "tag":
                    tag["sha"] = "b" * 40
                else:
                    main["commit"]["sha"] = "b" * 40
                return 123
            with patch("maximus_deploy.exact_pass", side_effect=changed):
                with self.assertRaisesRegex(Refuse, "READBACK_SOURCE_CHANGED"):
                    check_context(SHA, env, SHA, version, request, release_readback=True)

    def test_inventory_complete_or_refused(self):
        self.assertFalse(inventory(lambda _: page([])))
        self.assertTrue(inventory(lambda _: page([WORKER])))
        first = ["other-" + str(i) for i in range(100)]
        self.assertTrue(inventory(lambda path: page(first, 101) if "page=1&" in path else page([WORKER], 101, 2)))
        for result in ({"result": []}, page([], 1), page([WORKER, WORKER]), page([], 0, 2)):
            with self.assertRaises(Refuse):
                inventory(lambda _: result)

    def test_preflight_validates_public_address(self):
        def read(path):
            return {"result": {"subdomain": "test-subdomain"}} if path == "subdomain" else page([])
        self.assertEqual(preflight(read), (False, "https://" + WORKER + ".test-subdomain.workers.dev"))
        with self.assertRaises(Refuse):
            preflight(lambda _: {"result": {"subdomain": "bad.example/"}})

    def test_deployment_version_must_be_single_valid_version(self):
        uid = "12345678-1234-1234-1234-123456789abc"
        def read(versions):
            return lambda _: {"result": {"deployments": [{"versions": versions}]}}
        self.assertEqual(active_version(read([{"version_id": uid, "percentage": 100}])), uid)
        for versions in ([], [{"version_id": uid, "percentage": 50}], [{"version_id": "bad", "percentage": 100}]):
            with self.assertRaises(Refuse):
                active_version(read(versions))

    def test_config_initial_only(self):
        config = json.loads((Path(__file__).resolve().parents[1] / "wrangler.jsonc").read_text())
        validate_config(config)
        for change in ({"name": "another"}, {"vars": {"MAXIMUS_ENABLED": "1"}},
                       {"routes": ["example.com/*"]}, {"migrations": []}, {"preview_urls": True}):
            with self.assertRaises(Refuse):
                validate_config(config | change)


class DisabledReadback(unittest.TestCase):
    URL = "https://maximus-21percent.test-subdomain.workers.dev"
    VERSION = "12345678-1234-1234-1234-123456789abc"

    def response(self, status, body, cache="no-store", challenge=False):
        headers = Message()
        headers["Cache-Control"] = cache
        if challenge:
            headers["cf-mitigated"] = "challenge"
        return HTTPError(self.URL, status, "synthetic", headers, BytesIO(body))

    def test_exact_status_body_cache_and_named_user_agent(self):
        class Opener:
            def __init__(self, response):
                self.response = response
                self.request = None
            def open(self, request, timeout):
                self.request = request
                if timeout != 15:
                    raise AssertionError("timeout")
                raise self.response
        for method, path, status, body in PROBES:
            opener = Opener(self.response(status, body))
            self.assertTrue(public_probe(self.URL, method, path, status, body, opener))
            req = opener.request
            self.assertEqual(req.full_url, self.URL + path)
            self.assertEqual(req.get_method(), method)
            self.assertEqual(req.get_header("User-agent"), PROBE_AGENT)
            self.assertIsNone(req.get_header("Authorization"))
            self.assertIsNone(req.get_header("X-telegram-bot-api-secret-token"))
            self.assertEqual(req.data, b"{}" if method == "POST" else None)

    def test_wrong_response_not_accepted(self):
        for status, body, cache, challenge in (
            (403, b"error code: 1010", "no-store", False),
            (503, b"Cloudflare error 1105", "no-store", False),
            (503, b"Unavailable", "no-cache", False),
            (503, b"Unavailable", "x-no-store", False),
            (503, b"Unavailable", "no-store", True),
            (302, b"Unavailable", "no-store", False),
        ):
            class Opener:
                def open(inner, request, timeout):
                    raise self.response(status, body, cache, challenge)
            self.assertFalse(public_probe(self.URL, "POST", "/telegram", 503,
                                          b"Unavailable", Opener()))

    def test_network_failure_and_no_redirect(self):
        class Opener:
            def open(self, request, timeout):
                raise URLError("private diagnostic detail")
        self.assertFalse(public_probe(self.URL, "POST", "/telegram", 503,
                                      b"Unavailable", Opener()))
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.invalid/"))

    def reader(self, *, changed=False, enabled=False, secret=False):
        reads = 0
        def read(path):
            nonlocal reads
            if path.endswith("/settings"):
                bindings = [{"name": "MAXIMUS_ENABLED", "type": "plain_text",
                             "text": "1" if enabled else "0"}]
                if secret:
                    bindings.append({"name": "MAXIMUS_BOT_TOKEN", "type": "secret_text"})
                return {"result": {"bindings": bindings}}
            if path.endswith("/subdomain"):
                return {"result": {"enabled": True, "previews_enabled": False}}
            if "/deployments?" in path:
                reads += 1
                version = "22345678-1234-1234-1234-123456789abc" if changed and reads > 2 else self.VERSION
                return {"result": {"deployments": [{"versions": [
                    {"version_id": version, "percentage": 100}]}]}}
            self.fail("unexpected read")
        return read

    def test_readback_retries_only_synthetic_probes(self):
        calls, pauses = [], []
        def probe(url, *case):
            calls.append(case)
            return len(calls) > 3
        self.assertEqual(verify_disabled(self.reader(), self.URL, probe, pauses.append),
                         self.VERSION)
        self.assertEqual(calls, list(PROBES) * 2)
        self.assertEqual(pauses, [5])

    def test_readback_never_waives_failed_probe(self):
        calls, pauses = [], []
        def fail(url, *case):
            calls.append(case)
            return False
        with self.assertRaisesRegex(Refuse, "DISABLED_PUBLIC_PROBES_FAILED"):
            verify_disabled(self.reader(), self.URL, fail, pauses.append)
        self.assertEqual(calls, list(PROBES) * 3)
        self.assertEqual(pauses, [5, 10])

    def test_changed_active_version_and_enabled_or_secret_refused(self):
        for options, reason in (({"changed": True}, "ACTIVE_VERSION_CHANGED"),
                                ({"enabled": True}, "WORKER_NOT_DISABLED"),
                                ({"secret": True}, "UNEXPECTED_TELEGRAM_BINDINGS")):
            with self.assertRaisesRegex(Refuse, reason):
                verify_disabled(self.reader(**options), self.URL,
                                lambda *_: True, lambda *_: None)

if __name__ == "__main__":
    unittest.main()
