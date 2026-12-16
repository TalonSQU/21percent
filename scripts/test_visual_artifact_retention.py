import copy
import unittest

from check_portal_visual import VIEWS, baseline_fields, visual_retention_days


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.commit = "a"*40
        self.base = "b"*40
        self.event = {"pull_request": {
            "draft": False, "labels": [],
            "head": {"ref": "chore/example", "repo": {"id": 7}},
            "base": {"sha": self.base, "repo": {"id": 7}}}}
        names = [name for name, _, _, _ in VIEWS]
        names += [name+"-dark" for name, _, _, anchor in VIEWS
                  if not anchor.startswith("ruble/")]
        self.report = {"commit": self.commit, "baseline": self.base,
                       "views": [{"view": n, "baseline_rgb_identical": True,
                                  "changed_pixels_percent": 0.0} for n in names]}

    def decide(self, event_name="pull_request"):
        return visual_retention_days(self.report, event_name, self.event, self.commit)

    def test_exact_complete_pr(self):
        self.assertEqual(self.decide(), 3)

    def test_non_pr(self):
        for event in ("push", "workflow_dispatch", "", "pull_request_target"):
            self.assertEqual(self.decide(event), 14)

    def test_review_and_fork(self):
        original = copy.deepcopy(self.event)
        for key, value in (("draft", True), ("draft", None),
                           ("labels", [{"name": "retain-visual-evidence"}])):
            self.event = copy.deepcopy(original)
            self.event["pull_request"][key] = value
            self.assertEqual(self.decide(), 14)
        for branch in ("design/test", "qa/test", "QA/test"):
            self.event = copy.deepcopy(original)
            self.event["pull_request"]["head"]["ref"] = branch
            self.assertEqual(self.decide(), 14)
        self.event = copy.deepcopy(original)
        self.event["pull_request"]["head"]["repo"]["id"] = 8
        self.assertEqual(self.decide(), 14)

    def test_missing_duplicate_or_changed_view(self):
        original = copy.deepcopy(self.report)
        mutations = [
            lambda r: r["views"].pop(),
            lambda r: r["views"].__setitem__(0, r["views"][1]),
            lambda r: r["views"][0].update(baseline_rgb_identical=False),
            lambda r: r["views"][0].pop("baseline_rgb_identical"),
            lambda r: r["views"][0].update(changed_pixels_percent=0.1),
            lambda r: r["views"][0].update(changed_pixels_percent=False),
            lambda r: r["views"][0].update(baseline_status="new-route"),
            lambda r: r.update(baseline="0"*40),
            lambda r: r.update(commit="c"*40),
        ]
        for mutate in mutations:
            self.report = copy.deepcopy(original)
            mutate(self.report)
            self.assertEqual(self.decide(), 14)

    def test_rounded_zero_is_not_identical(self):
        width, height = 1920, 1080
        data = bytes(width*height*3)
        changed = b"\x01" + data[1:]
        old, new = (width, height, data), (width, height, changed)
        self.assertEqual(baseline_fields(old, old), {
            "changed_pixels_percent": 0, "baseline_rgb_identical": True})
        self.assertEqual(baseline_fields(new, old), {
            "changed_pixels_percent": 0, "baseline_rgb_identical": False})


if __name__ == "__main__":
    unittest.main()
