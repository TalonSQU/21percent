import json
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

from measure_portal import (summarize, summarize_records, resource_summary, compare_resources,
                            navigation_resource_totals, baseline_provenance,
                            navigation_phases, paired_phase_summary, NAV_PHASE_BOUNDARIES,
                            renderer_trace_summary, paired_renderer_summary, interval_union,
                            read_trace, trace_phase_summary, trace_renderer_sample,
                            TRACE_START, TRACE_END, TRACE_DOCUMENT, TRACE_INTERACTIVE,
                            TRACE_DCL, TRACE_LOAD, TRACE_PHASES)


class MeasurementSummaryTest(unittest.TestCase):
    def test_summary_small_sample(self):
        self.assertEqual(summarize([3, 1, 2, 4, 5]),
                         {"n": 5, "min": 1, "median": 3, "max": 5})

    def test_nearest_rank_p95(self):
        self.assertEqual(summarize(list(range(1, 21)))["p95"], 19)

    def test_bad_values_and_schema(self):
        for values in ([], [-1], [float("nan")], [float("inf")]):
            with self.assertRaises(ValueError):
                summarize(values)
        with self.assertRaises(ValueError):
            summarize_records([{"a": 1}, {"b": 2}])

    def test_aggregate_records(self):
        self.assertEqual(summarize_records([{"a": 1}, {"a": 3}])["a"]["median"], 2)


class ResourceAttributionTest(unittest.TestCase):
    def entry(self, path, size):
        return {"path": path, "transfer": size, "encoded": size, "decoded": size}

    def test_duplicates_missing_and_static_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.js").write_bytes(b"abc")
            rows = [
                {"transfer_bytes": 10, "resources": [self.entry("/app.js", 4), self.entry("/app.js", 6)]},
                {"transfer_bytes": 0, "resources": []},
            ]
            result = resource_summary(rows, root)
            self.assertEqual(result["/app.js"]["transfer"]["median"], 5)
            self.assertEqual(result["/app.js"]["requests"]["median"], 1)
            self.assertEqual(result["/app.js"]["static_bytes"], 3)
            diff = compare_resources(result, {})
            self.assertEqual(diff[0]["delta"], -5)
            self.assertEqual(diff[0]["after_transfer"], 0)

    def test_reject_inconsistent_and_invalid_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for rows in (
                [{"transfer_bytes": 1, "resources": [self.entry("/a", 2)]}],
                [{"transfer_bytes": 0, "resources": [self.entry("/a", -1)]}],
                [{"transfer_bytes": 1, "resources": [self.entry("/a", True)]}],
                [{"transfer_bytes": 1, "resources": [self.entry("https://example.invalid", 1)]}],
            ):
                with self.assertRaises(ValueError):
                    resource_summary(rows, tmp)


    def test_universe_directory_index_and_resource_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "universe").mkdir()
            (root / "universe/index.html").write_bytes(b"fixture")
            rows = [{"path": "/universe/", "transfer": 12, "encoded": 10, "decoded": 20},
                    {"path": "/cached.js", "transfer": 0, "encoded": 5, "decoded": 5}]
            sample = {"resources": rows, "transfer_bytes": 12}
            self.assertEqual(resource_summary([sample], root)["/universe/"]["static_bytes"], 7)
            self.assertEqual(navigation_resource_totals(sample), {
                "encoded_bytes": 15, "decoded_bytes": 25, "timing_entries": 2,
                "entries_with_transfer": 1})
            with self.assertRaisesRegex(ValueError, "reconcile"):
                navigation_resource_totals({**sample, "transfer_bytes": 11})

    def test_baseline_requires_exact_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "baseline.json"
            good = {"integrated_sha": "a" * 40, "tree_sha": "b" * 40}
            file.write_text(json.dumps({"provenance": good}), encoding="utf-8")
            self.assertEqual(baseline_provenance(file), good)
            for bad in ("main", "--help", "", 4):
                file.write_text(json.dumps({"provenance": {**good, "integrated_sha": bad}}),
                                encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid baseline SHA"):
                    baseline_provenance(file)


class NavigationPhasesTest(unittest.TestCase):
    def sample(self, offset=0):
        timing = {"startTime": 0, "responseStart": 3, "responseEnd": 8,
                  "domInteractive": 20 + offset, "domContentLoadedEventStart": 24 + offset,
                  "domContentLoadedEventEnd": 25 + offset, "domComplete": 30 + offset,
                  "loadEventStart": 31 + offset, "loadEventEnd": 32 + offset}
        return {"navigation_timing": timing, "ready_sample_ms": 50 + offset,
                "load_ms": timing["loadEventEnd"],
                "dom_content_loaded_ms": timing["domContentLoadedEventEnd"]}

    def test_intervals_reconcile_and_response_not_added(self):
        phases = navigation_phases(self.sample())
        self.assertEqual(sum(phases[key] for key, _, _ in NAV_PHASE_BOUNDARIES), 50)
        self.assertEqual(phases["navigation_to_interactive_ms"], 20)
        self.assertEqual(phases["document_response_window_ms"], 5)
        self.assertEqual(phases["load_to_ready_ms"], 18)
        # Streaming response may overlap document parsing.
        sample = self.sample()
        sample["navigation_timing"]["responseEnd"] = 22
        self.assertEqual(navigation_phases(sample)["document_response_end_ms"], 22)

    def test_zero_duration_allowed(self):
        sample = self.sample()
        sample["navigation_timing"]["loadEventStart"] = 32
        self.assertEqual(navigation_phases(sample)["load_handler_window_ms"], 0)

    def test_reject_incomplete_nonmonotonic_and_bad_types(self):
        for key, bad in (("domInteractive", 99), ("domInteractive", -1),
                         ("responseEnd", 2), ("responseStart", True),
                         ("domComplete", float("nan")), ("startTime", 1),
                         ("loadEventEnd", 31), ("domInteractive", "20")):
            sample = self.sample()
            sample["navigation_timing"][key] = bad
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                navigation_phases(sample)
        sample = self.sample()
        del sample["navigation_timing"]["domComplete"]
        with self.assertRaises(ValueError):
            navigation_phases(sample)

    def test_paired_signed_deltas_and_count(self):
        baseline = [self.sample(i) for i in range(5)]
        current = [self.sample(i + delta) for i, delta in enumerate([-3, -1, 0, 2, 4])]
        result = paired_phase_summary({"baseline": baseline, "current": current})
        self.assertEqual(result["paired_delta"]["navigation_to_interactive_ms"],
                         {"n": 5, "min": -3, "median": 0, "max": 4})
        self.assertEqual(result["paired_delta"]["document_response_window_ms"]["median"], 0)
        with self.assertRaises(ValueError):
            paired_phase_summary({"baseline": baseline, "current": current[:-1]})
        with self.assertRaises(ValueError):
            paired_phase_summary({"baseline": baseline})



class RendererWorkTest(unittest.TestCase):
    def marker(self, label, ts, pid=1, tid=2):
        return {"name": "TimeStamp", "ts": ts, "pid": pid, "tid": tid,
                "args": {"data": {"message": label}}}

    def event(self, name, ts, dur, pid=1, tid=2):
        return {"name": name, "ts": ts, "dur": dur, "pid": pid, "tid": tid, "ph": "X"}

    def trace(self):
        return [self.marker(TRACE_START, 1000), self.marker(TRACE_END, 11000),
                self.marker(TRACE_DOCUMENT, 2000), self.marker(TRACE_INTERACTIVE, 4000),
                self.marker(TRACE_DCL, 7000), self.marker(TRACE_LOAD, 9000),
                self.event("RunTask", 500, 7000), self.event("RunTask", 8000, 4000),
                self.event("EvaluateScript", 2000, 3000), self.event("FunctionCall", 3000, 3000),
                self.event("Layout", 6000, 500), self.event("UpdateLayoutTree", 6500, 700),
                self.event("Layout", 1000, 9000, pid=9)]

    def test_trace_union_clipping_and_thread_filter(self):
        report = renderer_trace_summary(self.trace())
        self.assertEqual(report["window_ms"], 10)
        self.assertEqual(report["task_event_ms"], 9.5)
        self.assertEqual(report["script_event_ms"], 4)
        self.assertEqual(report["layout_event_ms"], .5)
        self.assertEqual(report["compile_event_count"], 0)
        self.assertEqual(interval_union([(0, 2), (1, 3), (4, 5)]), 4)

    def test_missing_duplicate_and_bad_markers(self):
        for trace in (self.trace()[1:], self.trace() + [self.marker(TRACE_START, 5)],
                      [self.marker(TRACE_START, 30), self.marker(TRACE_END, 20)]):
            with self.assertRaises(ValueError):
                renderer_trace_summary(trace)
        with self.assertRaisesRegex(ValueError, "Missing required"):
            renderer_trace_summary(self.trace()[:6])
        trace = self.trace()
        next(e for e in trace if e["name"] == "RunTask")["dur"] = -1
        with self.assertRaises(ValueError):
            renderer_trace_summary(trace)

    def test_changed_thread_not_comparable_and_signed_pairs(self):
        trace = self.trace()
        trace[1]["pid"] = 9
        self.assertIsNone(renderer_trace_summary(trace))
        row = renderer_trace_summary(self.trace())
        report = paired_renderer_summary({"baseline": [row] * 5, "current": [None] + [row] * 4})
        self.assertEqual(report["status"], "NOT_COMPARABLE")
        self.assertEqual(report["changed_thread_pairs"], 1)
        self.assertNotIn("paired_delta", report)
        current = [{**row, "task_event_ms": row["task_event_ms"] + delta}
                   for delta in (-2, -1, 0, 1, 2)]
        report = paired_renderer_summary({"baseline": [row] * 5, "current": current})
        self.assertEqual(report["paired_delta"]["task_event_ms"],
                         {"n": 5, "min": -2, "median": 0, "max": 2})
        with self.assertRaises(ValueError):
            paired_renderer_summary({"baseline": [row] * 5, "current": current[:-1]})

    def test_phase_partition_crossing_overlap_and_zero_window(self):
        groups = {"layout": [(1000, 4000), (3000, 7000), (7000, 8000)],
                  "style": [(2500, 5000), (4000, 7500)]}
        result = trace_phase_summary(groups, [1000, 2000, 4000, 4000, 7000, 8000])
        self.assertEqual(result["interactive_to_dcl_window_ms"], 0)
        self.assertEqual(result["interactive_to_dcl_layout_event_ms"], 0)
        self.assertEqual(result["before_document_layout_event_count"], 1)
        self.assertEqual(result["document_to_interactive_layout_event_count"], 1)
        self.assertEqual(result["load_to_ready_layout_event_count"], 1)
        self.assertEqual(sum(result[f"{p}_layout_event_count"] for p in TRACE_PHASES), 3)
        self.assertAlmostEqual(sum(result[f"{p}_layout_event_ms"] for p in TRACE_PHASES), 7)
        self.assertAlmostEqual(sum(result[f"{p}_style_event_ms"] for p in TRACE_PHASES), 5)
        with self.assertRaisesRegex(ValueError, "Nonmonotonic"):
            trace_phase_summary(groups, [1000, 2000, 4000, 3000, 7000, 8000])

    def test_missing_or_changed_lifecycle_marker(self):
        trace = self.trace()
        trace.pop(2)
        with self.assertRaisesRegex(ValueError, "marker"):
            renderer_trace_summary(trace)
        trace = self.trace()
        trace[3]["tid"] = 9
        self.assertIsNone(renderer_trace_summary(trace))

    def test_lifecycle_script_removed_on_trace_failure(self):
        from unittest.mock import patch
        dev = Mock()
        dev.call.side_effect = [{"identifier": "fixture"}, RuntimeError("trace failed"), {}]
        with self.assertRaisesRegex(RuntimeError, "trace failed"):
            trace_renderer_sample(dev, Mock(), "http://127.0.0.1/")
        dev.call.assert_called_with("Page.removeScriptToEvaluateOnNewDocument",
                                    identifier="fixture")
        with patch("measure_portal.navigate", side_effect=ValueError("navigation failed")), \
                patch("measure_portal.read_trace", return_value=[]):
            dev = Mock()
            dev.call.side_effect = [{"identifier": "fixture"}, {}, ({}, {"stream": "s"}), {}]
            with self.assertRaisesRegex(ValueError, "navigation failed"):
                trace_renderer_sample(dev, Mock(), "http://127.0.0.1/")
            dev.call.assert_called_with("Page.removeScriptToEvaluateOnNewDocument",
                                        identifier="fixture")

    def test_trace_stream_closed_on_success_and_failure(self):
        dev = Mock()
        dev.call.side_effect = [{"data": '{"traceEvents":[]}', "eof": True}, {}]
        self.assertEqual(read_trace(dev, {"stream": "s", "dataLossOccurred": False}), [])
        dev.call.assert_called_with("IO.close", handle="s")
        dev.reset_mock(side_effect=True)
        with self.assertRaisesRegex(ValueError, "data loss"):
            read_trace(dev, {"stream": "s", "dataLossOccurred": True})
        dev.call.assert_called_once_with("IO.close", handle="s")



class SignalNavProfileTest(unittest.TestCase):
    def test_isolated_cli_emits_distinct_markers_and_preserves_full_report(self):
        from measure_portal import main
        from contextlib import redirect_stdout
        import io
        sample = {"commit": "a" * 40, "profile": "signal-nav-only",
                  "signal_nav_attribution": {"baseline_commit": "b" * 40,
                    "method": "paired", "cache_modes": {
                      "disabled": {"navigation": {}, "differences": [], "phase_attribution": {}},
                      "enabled": {"navigation": {}, "differences": [], "phase_attribution": {}}},
                    "renderer_attribution": {"disabled": {"status": "OBSERVED"},
                                             "enabled": {"status": "NOT_COMPARABLE"}}}}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "profile.json"
            stream = io.StringIO()
            with patch("sys.argv", ["measure_portal.py", "--signal-nav-only", "--out", str(out)]), \
                 patch("measure_portal.shutil.which", return_value="/synthetic/chrome"), \
                 patch("measure_portal.measure", return_value=sample) as measure_mock, redirect_stdout(stream):
                main()
            measure_mock.assert_called_once_with("/synthetic/chrome", False, False, signal_nav_only=True, controlled_cache=False)
            self.assertEqual(json.loads(out.read_text()), sample)
            markers = [line.split(" ", 1)[0] for line in stream.getvalue().splitlines()]
            self.assertEqual(markers, ["SIGNAL_NAV_ATTRIBUTION", "SIGNAL_NAV_PHASES",
                                       "SIGNAL_NAV_RENDERER", "SIGNAL_NAV_PROFILE"])

    def test_controlled_cache_requires_focused_mode(self):
        from measure_portal import main
        from contextlib import redirect_stderr
        import io
        with patch("sys.argv", ["measure_portal.py", "--controlled-cache"]), \
             patch("measure_portal.measure") as measure_mock, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main()
            self.assertEqual(exc.exception.code, 2)
            measure_mock.assert_not_called()

    def test_explicit_cache_policy_is_opt_in(self):
        from check_portal_visual import serve
        from urllib.request import urlopen
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_bytes(b"synthetic fixture")
            for controlled in (False, True):
                with serve(root, controlled_cache=controlled) as url:
                    with urlopen(url + "index.html", timeout=5) as response:
                        self.assertEqual(response.read(), b"synthetic fixture")
                        self.assertEqual(response.headers.get("Cache-Control"),
                                         "max-age=3600" if controlled else None)

    def test_conflicting_flags_refused_before_browser_launch(self):
        from measure_portal import main
        from contextlib import redirect_stderr
        import io
        for flag in ("--resource-baseline", "--universe-baseline"):
            with patch("sys.argv", ["measure_portal.py", "--signal-nav-only", flag]), \
                 patch("measure_portal.measure") as measure_mock, redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    main()
                self.assertEqual(exc.exception.code, 2)
                measure_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
