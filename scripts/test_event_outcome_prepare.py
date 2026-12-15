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
