import os
import unittest
from unittest.mock import patch
from event_outcome_prepare import prepare, child_env, digest
from test_event_outcome_source import SourceTests, CURRENT, NOW


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.fixture = SourceTests()
        self.fixture.setUp()

    def generator(self, packet):
        self.assertEqual(set(packet), {"draft", "issue", "config"})
        draft = packet["draft"]
        source = draft["source"]
        registry, index = "fixture registry", "fixture html"
        common = {"sourceIssue": source["issue"], "sourceSha256": source["sha256"],
                  "publicationAuthorized": False, "deploymentAuthorized": False}
        return {"draft": {**draft, "source": {**source, "baseSha": CURRENT}},
                "registryText": registry, "index": index,
                "evidence": {**common, "status": "OUTCOME_PUBLICATION_PREPARED", "baseSha": CURRENT,
                             "candidateEventsSha256": digest(registry), "candidateIndexSha256": digest(index)},
                "refreshEvidence": {**common, "status": "OUTCOME_REFRESH_SCOPE_MATCH",
                    "previousBaseSha": source["baseSha"], "currentBaseSha": CURRENT,
                    "originalDraftRevalidated": True}}

    def run_prepare(self, generator=None):
        f = self.fixture
        return prepare(f.data, f.receipt, CURRENT, f.request, generator or self.generator, NOW)

    def test_composition(self):
        result = self.run_prepare()
        self.assertEqual(result["status"], "OUTCOME_CANDIDATE_PREPARED")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["deployment_authorized"])
        self.assertEqual(result["publication"]["candidateEventsSha256"], digest(result["registryText"]))

    def test_modified_output_or_authorization_refused(self):
        for key, value in (("registryText", "changed"), ("index", "changed")):
            def generate(packet):
                result = self.generator(packet)
                result[key] = value
                return result
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_prepare(generate)
        def generate(packet):
            result = self.generator(packet)
            result["evidence"]["deploymentAuthorized"] = True
            return result
        with self.assertRaises(ValueError):
            self.run_prepare(generate)

    def test_source_changes_after_generation(self):
        def generate(packet):
            self.fixture.responses["issues/236"]["body"] = "changed"
            return self.generator(packet)
        with self.assertRaises(ValueError):
            self.run_prepare(generate)

    def test_refused_source_never_generates(self):
        self.fixture.responses["issues/236"]["state"] = "closed"
        def generate(_):
            self.fail("generation must not run")
        with self.assertRaises(ValueError):
            self.run_prepare(generate)

    def test_credentials_not_in_child_environment(self):
        with patch.dict(os.environ, {"PATH": "fixture", "GH_TOKEN": "fixture", "CLOUDFLARE_API_TOKEN": "fixture",
                                     "NODE_OPTIONS": "fixture", "GIT_DIR": "fixture", "TELEGRAM_WEBHOOK_SECRET": "fixture"}, clear=True):
            self.assertEqual(child_env(), {"PATH": "fixture"})


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.fixture = SourceTests()
        self.fixture.setUp()

    def invoke(self, *, url="https://artifactstore.blob.core.windows.net/path?signature=synthetic",
               code=302, data=None, extra_location=False, second_redirect=False):
        from email.message import Message
        from io import BytesIO
        from urllib.error import HTTPError
        from event_outcome_prepare import download_archive
        calls = []
        body = self.fixture.data if data is None else data

        class Response(BytesIO):
            def getcode(self):
                return 200

        class Client:
            def open(self, request, timeout):
                calls.append(request)
                if len(calls) == 1:
                    headers = Message()
                    headers.add_header("Location", url)
                    if extra_location:
                        headers.add_header("Location", url)
                    raise HTTPError(request.full_url, code, "synthetic", headers, BytesIO())
                if second_redirect:
                    raise HTTPError(request.full_url, 302, "synthetic", Message(), BytesIO())
                return Response(body)

        def fetch():
            return download_archive(self.fixture.receipt, "synthetic-token", opener=Client())
        return fetch, calls

    def test_exact_download_and_credential_separation(self):
        fetch, calls = self.invoke()
        self.assertEqual(fetch(), self.fixture.data)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].full_url,
            "https://api.github.com/repos/TalonSQU/21percent/actions/artifacts/7/zip")
        self.assertEqual(calls[0].get_header("Authorization"), "Bearer synthetic-token")
        self.assertEqual(calls[1].get_method(), "GET")
        self.assertFalse(any(k.lower() in ("authorization", "cookie", "referer")
                            for k, _ in calls[1].header_items()))

    def test_bad_redirects_never_reach_storage(self):
        for url in ("http://artifactstore.blob.core.windows.net/path?x=1",
                    "https://artifactstore.blob.core.windows.net.example.org/path?x=1",
                    "https://user@artifactstore.blob.core.windows.net/path?x=1",
                    "https://artifactstore.blob.core.windows.net:444/path?x=1",
                    "https://127.0.0.1/path?x=1",
                    "https://artifactstore.blob.core.windows.net/path?x=1#fragment"):
            with self.subTest(url=url):
                fetch, calls = self.invoke(url=url)
                with self.assertRaises(ValueError):
                    fetch()
                self.assertEqual(len(calls), 1)
        for kwargs in ({"code": 307}, {"extra_location": True}):
            fetch, calls = self.invoke(**kwargs)
            with self.assertRaises(ValueError):
                fetch()
            self.assertEqual(len(calls), 1)

    def test_bad_bytes_or_second_redirect_no_retry(self):
        from event_outcome_source import MAX_ZIP
        for kwargs in ({"data": b"wrong"}, {"data": b"x"*(MAX_ZIP+1)},
                       {"second_redirect": True}):
            fetch, calls = self.invoke(**kwargs)
            with self.assertRaisesRegex(ValueError, "OUTCOME_DOWNLOAD_REFUSED"):
                fetch()
            self.assertEqual(len(calls), 2)
