#!/usr/bin/env python3
"""Repeatable local Chromium lab measurements; not field Core Web Vitals."""
import argparse
import base64
from contextlib import contextmanager
import io
import json
import math
import os
import platform
import re
from pathlib import Path
import shutil
import statistics
import subprocess
import tarfile
import tempfile
import time
from urllib.request import urlopen

from browser_diagnostics import browser_process
from check_portal_visual import DevTools, serve, ensure

ROOT = Path(__file__).resolve().parents[1]
REPEATS = 20
NAV_REPEATS = 5


def summarize(values):
    if not values or any(not math.isfinite(x) or x < 0 for x in values):
        raise ValueError("Invalid samples")
    ordered = sorted(values)
    result = {"n": len(values), "min": round(ordered[0], 3),
              "median": round(statistics.median(ordered), 3),
              "max": round(ordered[-1], 3)}
    if len(values) >= 20:
        result["p95"] = round(ordered[math.ceil(.95 * len(values)) - 1], 3)
    return result


def summarize_records(records):
    if not records or any(set(row) != set(records[0]) for row in records):
        raise ValueError("Inconsistent sample records")
    return {key: summarize([row[key] for row in records]) for key in records[0]}


def wait_for(predicate, process, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        try:
            result = predicate()
            if result:
                return result
        except (OSError, ValueError, RuntimeError):
            pass
        time.sleep(.05)
    raise RuntimeError("Measurement readiness timeout")


def endpoint(profile):
    try:
        port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
        if not port.isdecimal():
            return None
        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
            return next((x["webSocketDebuggerUrl"] for x in json.load(response)
                         if x.get("type") == "page" and x.get("webSocketDebuggerUrl")), None)
    except (OSError, ValueError, IndexError):
        return None


def navigate(dev, proc, url, research=False, oasis=False, resource_rows=False, universe=False, *, profile_details=False):
    ready = ("document.body?.classList.contains('live-ready')" if research else
             "!document.getElementById('library-controls')?.hidden && "
             "!!document.querySelector('#resource-grid .reader-open')")
    if oasis:
        ready = "document.body?.dataset.oasisReady==='true'"
    if universe:
        ready = "document.body?.dataset.universeReady==='true' && document.querySelectorAll('.constellation-node').length===6"
    previous_origin = dev.evaluate("performance.timeOrigin")
    dev.call("Page.navigate", url=url)
    wait_for(lambda: dev.evaluate("location.href===" + json.dumps(url) +
             " && performance.timeOrigin!==" + json.dumps(previous_origin) +
             " && document.readyState==='complete' && (" + ready + ")"), proc)
    return dev.evaluate("""(async()=>{
      const observed=performance.now();
      await document.fonts.ready;
      const fonts=performance.now();
      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const frames=performance.now();
      const n=performance.getEntriesByType('navigation')[0];
      if(!n||!n.loadEventEnd)throw Error('Missing completed navigation timing');
      const entries=[n,...performance.getEntriesByType('resource')];
      const result={dom_content_loaded_ms:n.domContentLoadedEventEnd,
                    load_ms:n.loadEventEnd, ready_sample_ms:performance.now(),
                    transfer_bytes:entries.reduce((a,r)=>a+r.transferSize,0)};
      if(""" + ("true" if profile_details else "false") + """){
        result.ready_observed_ms=observed;
        result.font_wait_ms=fonts-observed;
        result.frame_wait_ms=frames-fonts;
        result.cache_local_entries=0;
        result.cache_validated_entries=0;
        result.cache_network_entries=0;
        result.cache_unclassified_entries=0;
        for(const e of entries){
          if(new URL(e.name).origin!==location.origin || e.encodedBodySize<=0)
            result.cache_unclassified_entries++;
          else if(e.transferSize===0)result.cache_local_entries++;
          else if(e.transferSize===300)result.cache_validated_entries++;
          else if(e.transferSize===e.encodedBodySize+300)result.cache_network_entries++;
          else result.cache_unclassified_entries++;
        }
      }
      if(""" + ("true" if resource_rows and not universe else "false") + """){
        result.navigation_timing=Object.fromEntries([
          'startTime','responseStart','responseEnd','domInteractive',
          'domContentLoadedEventStart','domContentLoadedEventEnd','domComplete',
          'loadEventStart','loadEventEnd'
        ].map(key=>[key,n[key]]));
      }
      if(""" + ("true" if resource_rows else "false") + """){
        result.resources=entries.map(e=>{
          const u=new URL(e.name);
          // Keep canonical local paths only; no origins, queries or inline data.
          const path=u.origin===location.origin?u.pathname:
            (u.protocol==='data:'||u.protocol==='blob:'?'[inline]':'[external]');
          return {path,transfer:e.transferSize,encoded:e.encodedBodySize,
                  decoded:e.decodedBodySize};
        });
      }
      return result;
    })()""")


def resource_summary(samples, directory):
    """Account for each observed byte and zero-fill paths absent in a navigation."""
    metrics = ("transfer", "encoded", "decoded")
    per_sample = []
    for sample in samples:
        grouped = {}
        for entry in sample["resources"]:
            path = entry["path"]
            if not isinstance(path, str) or not (path.startswith("/") or path in ("[inline]", "[external]")):
                raise ValueError("Unexpected resource identifier")
            row = grouped.setdefault(path, dict.fromkeys(metrics + ("requests",), 0))
            for key in metrics:
                value = entry[key]
                if type(value) is not int or value < 0:
                    raise ValueError("Invalid resource size")
                row[key] += value
            row["requests"] += 1
        if sum(row["transfer"] for row in grouped.values()) != sample["transfer_bytes"]:
            raise ValueError("Resource bytes do not reconcile")
        per_sample.append(grouped)
    if not per_sample:
        raise ValueError("No resource samples")
    result = {}
    root = Path(directory).resolve()
    for path in sorted(set().union(*(row.keys() for row in per_sample))):
        static = None
        if path.startswith("/"):
            from urllib.parse import unquote
            file = (root / unquote(path.lstrip("/"))).resolve()
            if path.endswith("/"):
                file = (file / "index.html").resolve()
            if file.is_relative_to(root) and file.is_file():
                static = file.stat().st_size
        result[path] = {"static_bytes": static,
                        **{key: summarize([row.get(path, {}).get(key, 0) for row in per_sample])
                           for key in metrics + ("requests",)}}
    return result


def compare_resources(before, after):
    """Report differences in resource medians, not a sum of median totals."""
    rows = []
    for path in sorted(set(before) | set(after)):
        a, b = before.get(path, {}), after.get(path, {})
        old = a.get("transfer", {}).get("median", 0)
        new = b.get("transfer", {}).get("median", 0)
        rows.append({"path": path, "before_transfer": old, "after_transfer": new,
                     "delta": new - old, "before_static": a.get("static_bytes"),
                     "after_static": b.get("static_bytes")})
    return sorted(rows, key=lambda row: (-abs(row["delta"]), row["path"]))


def navigation_resource_totals(sample):
    """Count observed entries, not HTTP requests inferred from cached entries."""
    rows = sample["resources"]
    if sum(row["transfer"] for row in rows) != sample["transfer_bytes"]:
        raise ValueError("Resource bytes do not reconcile")
    return {"encoded_bytes": sum(row["encoded"] for row in rows),
            "decoded_bytes": sum(row["decoded"] for row in rows),
            "timing_entries": len(rows),
            "entries_with_transfer": sum(row["transfer"] > 0 for row in rows)}


# Consecutive milestones are wall-clock intervals, not exclusive CPU costs.
NAV_PHASE_BOUNDARIES = (
    ("navigation_to_interactive_ms", "startTime", "domInteractive"),
    ("interactive_to_dcl_start_ms", "domInteractive", "domContentLoadedEventStart"),
    ("dcl_handler_window_ms", "domContentLoadedEventStart", "domContentLoadedEventEnd"),
    ("dcl_end_to_complete_ms", "domContentLoadedEventEnd", "domComplete"),
    ("complete_to_load_start_ms", "domComplete", "loadEventStart"),
    ("load_handler_window_ms", "loadEventStart", "loadEventEnd"),
    ("load_to_ready_ms", "loadEventEnd", "ready"),
)


def navigation_phases(sample):
    timing = dict(sample["navigation_timing"])
    timing["ready"] = sample["ready_sample_ms"]
    required = {key for _, a, b in NAV_PHASE_BOUNDARIES for key in (a, b)}
    required.update(("responseStart", "responseEnd"))
    if any(key not in timing or type(timing[key]) not in (int, float)
           or not math.isfinite(timing[key]) or timing[key] < 0 for key in required):
        raise ValueError("Invalid navigation timing")
    if timing["startTime"] != 0 or timing["loadEventEnd"] <= 0:
        raise ValueError("Expected complete navigation")
    if (timing["loadEventEnd"] != sample["load_ms"] or
            timing["domContentLoadedEventEnd"] != sample["dom_content_loaded_ms"]):
        raise ValueError("Navigation timing differs from sample")
    result = {}
    for name, a, b in NAV_PHASE_BOUNDARIES:
        duration = timing[b] - timing[a]
        if duration < 0:
            raise ValueError("Nonmonotonic navigation milestones")
        result[name] = duration
    if not math.isclose(sum(result.values()), timing["ready"], rel_tol=0, abs_tol=1e-6):
        raise ValueError("Navigation phases do not reconcile")
    # Document response timing can overlap parsing. Do not add it to the phases.
    if not 0 <= timing["responseStart"] <= timing["responseEnd"] <= timing["loadEventEnd"]:
        raise ValueError("Nonmonotonic document response")
    return {**result, "document_response_start_ms": timing["responseStart"],
            "document_response_end_ms": timing["responseEnd"],
            "document_response_window_ms": timing["responseEnd"] - timing["responseStart"]}


def paired_phase_summary(samples):
    if set(samples) != {"baseline", "current"}:
        raise ValueError("Missing paired navigation groups")
    if any(len(rows) != NAV_REPEATS for rows in samples.values()):
        raise ValueError("Incomplete paired navigation sample")
    phases = {key: [navigation_phases(row) for row in rows] for key, rows in samples.items()}
    paired_delta = {}
    for key in phases["baseline"][0]:
        differences = [b[key] - a[key] for a, b in zip(phases["baseline"], phases["current"])]
        paired_delta[key] = {"n": len(differences), "min": round(min(differences), 3),
                             "median": round(statistics.median(differences), 3),
                             "max": round(max(differences), 3)}
    return {"method": "wall-clock intervals; response timings overlap; delta = current minus baseline per pair",
            "baseline": summarize_records(phases["baseline"]),
            "current": summarize_records(phases["current"]),
            "paired_delta": paired_delta}



# Use a bounded trace instead of subtracting counters that may reset on navigation.
TRACE_START = "21-lab-renderer-start"
TRACE_END = "21-lab-renderer-end"
TRACE_DOCUMENT = "21-lab-renderer-document"
TRACE_INTERACTIVE = "21-lab-renderer-interactive"
TRACE_DCL = "21-lab-renderer-dcl"
TRACE_LOAD = "21-lab-renderer-load"
TRACE_MARKERS = (TRACE_START, TRACE_DOCUMENT, TRACE_INTERACTIVE, TRACE_DCL,
                 TRACE_LOAD, TRACE_END)
TRACE_PHASES = ("before_document", "document_to_interactive", "interactive_to_dcl",
                "dcl_to_load", "load_to_ready")
# Only installed for the dedicated trace navigation, not ordinary benchmarks.
TRACE_LIFECYCLE_SCRIPT = """
(() => {
  console.timeStamp('21-lab-renderer-document');
  function ready() {
    if (document.readyState === 'interactive') {
      console.timeStamp('21-lab-renderer-interactive');
      document.removeEventListener('readystatechange', ready);
    }
  }
  document.addEventListener('readystatechange', ready);
  document.addEventListener('DOMContentLoaded',
    () => console.timeStamp('21-lab-renderer-dcl'), {once: true});
  window.addEventListener('load',
    () => console.timeStamp('21-lab-renderer-load'), {once: true});
})();
"""
TRACE_LIMIT = 8 * 1024 * 1024
TRACE_GROUPS = {
    "task": {"RunTask"},
    "script": {"EvaluateScript", "FunctionCall"},
    "compile": {"V8.CompileScript", "V8.CompileCode", "CompileScript"},
    "layout": {"Layout"},
    "style": {"UpdateLayoutTree", "RecalculateStyles"},
}


def read_trace(dev, complete):
    handle = complete.get("stream")
    if not isinstance(handle, str) or not handle:
        raise ValueError("Missing trace stream")
    try:
        if complete.get("dataLossOccurred") is not False:
            raise ValueError("Trace data loss or missing status")
        data = bytearray()
        for _ in range(TRACE_LIMIT // 65536 + 1):
            row = dev.call("IO.read", handle=handle, size=65536)
            text = row["data"]
            chunk = base64.b64decode(text, validate=True) if row.get("base64Encoded") else text.encode("utf-8")
            data.extend(chunk)
            if len(data) > TRACE_LIMIT:
                raise ValueError("Trace exceeds bounded size")
            if row.get("eof"):
                result = json.loads(data)
                if not isinstance(result.get("traceEvents"), list):
                    raise ValueError("Missing trace events")
                return result["traceEvents"]
            if not chunk:
                raise ValueError("Empty trace chunk before EOF")
        raise ValueError("Trace exceeds bounded read count")
    finally:
        dev.call("IO.close", handle=handle)


def trace_renderer_sample(dev, proc, url):
    script_id = dev.call("Page.addScriptToEvaluateOnNewDocument",
                         source=TRACE_LIFECYCLE_SCRIPT)["identifier"]
    try:
        dev.call("Tracing.start", transferMode="ReturnAsStream", streamFormat="json",
                 traceConfig={"recordMode": "recordUntilFull",
                              "includedCategories": ["devtools.timeline",
                                  "disabled-by-default-devtools.timeline", "toplevel", "v8"]})
        try:
            dev.evaluate("console.timeStamp(" + json.dumps(TRACE_START) + ")")
            navigate(dev, proc, url)
            dev.evaluate("console.timeStamp(" + json.dumps(TRACE_END) + ")")
        finally:
            _, complete = dev.call("Tracing.end", _event="Tracing.tracingComplete")
            events = read_trace(dev, complete)
    finally:
        dev.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script_id)
    return renderer_trace_summary(events)


def interval_union(intervals):
    total = 0
    right = -1
    for start, end in sorted(intervals):
        if start > right:
            total += end - start
        elif end > right:
            total += end - right
        right = max(right, end)
    return total


def trace_phase_summary(groups, boundaries):
    """Partition layout/style unions; count each clipped event in its start phase."""
    if len(boundaries) != len(TRACE_PHASES) + 1 or any(
            b < a for a, b in zip(boundaries, boundaries[1:])):
        raise ValueError("Nonmonotonic trace phase boundaries")
    phases = list(zip(TRACE_PHASES, boundaries, boundaries[1:]))
    result = {name + "_window_ms": (end - start) / 1000
              for name, start, end in phases}
    for key in ("layout", "style"):
        durations, counts = [], []
        for name, start, end in phases:
            rows = [(max(a, start), min(b, end)) for a, b in groups[key]
                    if min(b, end) > max(a, start)]
            duration = interval_union(rows)
            count = sum(start <= a < end for a, _ in groups[key])
            durations.append(duration)
            counts.append(count)
            result[f"{name}_{key}_event_ms"] = duration / 1000
            result[f"{name}_{key}_event_count"] = count
        if not math.isclose(sum(durations), interval_union(groups[key]),
                            rel_tol=0, abs_tol=1e-6) or sum(counts) != len(groups[key]):
            raise ValueError("Trace phases do not reconcile")
    return result


def renderer_trace_summary(events):
    def marker(label):
        matches = [e for e in events if e.get("name") == "TimeStamp"
                   and e.get("args", {}).get("data", {}).get("message") == label]
        if len(matches) != 1:
            raise ValueError("Missing or duplicate renderer trace marker")
        event = matches[0]
        if type(event.get("ts")) not in (int, float) or not math.isfinite(event["ts"]):
            raise ValueError("Invalid trace marker timestamp")
        if type(event.get("pid")) is not int or type(event.get("tid")) is not int:
            raise ValueError("Invalid trace marker thread")
        return event

    markers = [marker(label) for label in TRACE_MARKERS]
    boundaries = [event["ts"] for event in markers]
    start, end = boundaries[0], boundaries[-1]
    if end <= start or any(b < a for a, b in zip(boundaries, boundaries[1:])):
        raise ValueError("Nonmonotonic trace markers")
    thread = (markers[0]["pid"], markers[0]["tid"])
    if any((event["pid"], event["tid"]) != thread for event in markers):
        return None
    groups = {key: [] for key in TRACE_GROUPS}
    names = {name: key for key, values in TRACE_GROUPS.items() for name in values}
    for event in events:
        if (event.get("pid"), event.get("tid")) != thread or event.get("name") not in names:
            continue
        if event.get("ph") != "X":
            continue  # Only completed duration events; no guesses about async spans.
        ts, dur = event.get("ts"), event.get("dur")
        if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in (ts, dur)):
            raise ValueError("Invalid trace duration")
        left, right = max(start, ts), min(end, ts + dur)
        if right > left:
            groups[names[event["name"]]].append((left, right))
    # A loaded portal must produce task, script, layout and style events.
    # Compilation may legitimately be absent (e.g. cached code).
    if any(not groups[key] for key in ("task", "script", "layout", "style")):
        raise ValueError("Missing required renderer trace events: " +
                         ",".join(key for key in ("task", "script", "layout", "style") if not groups[key]))
    return {"window_ms": (end - start) / 1000,
            **{key + "_event_ms": interval_union(rows) / 1000 for key, rows in groups.items()},
            **{key + "_event_count": len(rows) for key, rows in groups.items()},
            **trace_phase_summary(groups, boundaries)}


def paired_renderer_summary(samples):
    if set(samples) != {"baseline", "current"} or any(
            len(rows) != NAV_REPEATS for rows in samples.values()):
        raise ValueError("Incomplete paired renderer sample")
    dropped = sum(a is None or b is None for a, b in
                  zip(samples["baseline"], samples["current"]))
    method = ("same-origin reload; trace marker window on one renderer thread; "
              "union of completed events within each category; overlapping categories not additive; "
              "injected document/interactive/DCL/load markers partition layout/style; "
              "counts assigned to the phase of each clipped event start")
    if dropped:
        return {"status": "NOT_COMPARABLE", "method": method,
                "changed_thread_pairs": dropped, "expected_pairs": NAV_REPEATS}
    baseline, current = samples["baseline"], samples["current"]
    if any(set(row) != set(baseline[0]) for row in baseline + current):
        raise ValueError("Inconsistent renderer sample records")
    deltas = {}
    for key in baseline[0]:
        differences = [b[key] - a[key] for a, b in zip(baseline, current)]
        deltas[key] = {"n": len(differences), "min": round(min(differences), 3),
                       "median": round(statistics.median(differences), 3),
                       "max": round(max(differences), 3)}
    return {"status": "OBSERVED", "method": method, "changed_thread_pairs": 0,
            "baseline": summarize_records(baseline), "current": summarize_records(current),
            "paired_delta": deltas}


def measure_renderer_work(dev, proc, origins, route):
    """Separate diagnostic series: never alter the existing navigation sample."""
    report = {}
    for disabled in (True, False):
        dev.call("Network.setCacheDisabled", cacheDisabled=disabled)
        samples = {key: [] for key in origins}
        for i in range(NAV_REPEATS):
            order = ("baseline", "current") if i % 2 == 0 else ("current", "baseline")
            for key in order:
                url = origins[key] + route
                navigate(dev, proc, url)
                ensure(dev.evaluate("window.__labErrors===0"), "Page error during renderer preload")
                sample = trace_renderer_sample(dev, proc, url)
                ensure(dev.evaluate("window.__labErrors===0"), "Page error during renderer measurement")
                samples[key].append(sample)
        report["disabled" if disabled else "enabled"] = paired_renderer_summary(samples)
    return report


def baseline_provenance(path):
    provenance = json.loads(path.read_text(encoding="utf-8"))["provenance"]
    for key in ("integrated_sha", "tree_sha"):
        if not isinstance(provenance.get(key), str) or not re.fullmatch(r"[a-f0-9]{40}", provenance[key]):
            raise ValueError("Invalid baseline SHA")
    return provenance


@contextmanager
def historical_docs(baseline_path=None):
    """Serve the immutable integrated baseline without changing the checkout."""
    provenance = baseline_provenance(baseline_path or ROOT / "benchmarks/portal-baseline.json")
    sha = provenance["integrated_sha"]
    tree = subprocess.check_output(["git", "rev-parse", sha + "^{tree}"],
                                   cwd=ROOT, text=True, timeout=15).strip()
    if tree != provenance["tree_sha"]:
        raise ValueError("Historical baseline tree mismatch")
    archive = subprocess.check_output(["git", "archive", "--format=tar", sha, "docs"],
                                      cwd=ROOT, timeout=30)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for member in tar.getmembers():
                if not (member.isfile() or member.isdir()) or not (root / member.name).resolve().is_relative_to(root):
                    raise ValueError("Unsafe historical archive")
            tar.extractall(root, filter="data")
        yield sha, root / "docs"


def paired_resource_measurement(dev, proc, current_url, universe=False, *, baseline_path=None, trace_renderer=True,
                                controlled_cache=False, profile_details=False):
    """Alternate five A/B navigations per cache mode on the same runner."""
    if baseline_path is None and universe:
        baseline_path = ROOT / "benchmarks/universe-baseline.json"
    route = "universe/" if universe else "index.html"
    with historical_docs(baseline_path) as (sha, before_dir), serve(before_dir, controlled_cache=controlled_cache) as before_url:
        report = {"schema": 1, "baseline_commit": sha,
                  "method": "same browser, separate loopback origins, alternating A/B; "
                            "five navigations per cache mode; one warmup per origin",
                  "cache_modes": {}}
        if profile_details:
            report["cache_policy"] = "max-age=3600" if controlled_cache else "server default (heuristic freshness possible)"
        if universe:
            report["route"] = "/universe/"
        origins = {"baseline": before_url, "current": current_url}
        directories = {"baseline": before_dir, "current": ROOT / "docs"}
        for disabled in (True, False):
            dev.call("Network.setCacheDisabled", cacheDisabled=disabled)
            if not disabled:
                for url in origins.values():
                    navigate(dev, proc, url + route, universe=universe)
                    ensure(dev.evaluate("window.__labErrors===0"), "Page error during warmup")
            samples = {key: [] for key in origins}
            for i in range(NAV_REPEATS):
                order = ("baseline", "current") if i % 2 == 0 else ("current", "baseline")
                for key in order:
                    sample = navigate(dev, proc, origins[key] + route, resource_rows=True, universe=universe,
                                      profile_details=profile_details)
                    ensure(dev.evaluate("window.__labErrors===0"), "Page error during paired navigation")
                    samples[key].append(sample)
            summaries = {key: resource_summary(rows, directories[key]) for key, rows in samples.items()}
            navigation = {key: summarize_records([
                {**{k: v for k, v in row.items() if k not in ("resources", "navigation_timing")},
                 **(navigation_resource_totals(row) if universe else {})}
                for row in rows]) for key, rows in samples.items()}
            if universe:
                ensure(all("[external]" not in value for value in summaries.values()),
                       "Unexpected external resource on universe route")
            report["cache_modes"]["disabled" if disabled else "enabled"] = {
                "navigation": navigation, "resources": summaries,
                "differences": compare_resources(summaries["baseline"], summaries["current"])}
            if not universe:
                report["cache_modes"]["disabled" if disabled else "enabled"]["phase_attribution"] = paired_phase_summary(samples)
        if not universe and trace_renderer:
            report["renderer_attribution"] = measure_renderer_work(dev, proc, origins, route)
        return report


def interaction(dev, action, verify):
    # The first duration is synchronous dispatch + DOM update. The second is
    # a two-animation-frame observation, not real input latency or INP.
    return dev.evaluate("""(async()=>{
      const act=(i)=>{""" + action + """};
      const check=(i)=>{return (""" + verify + """);};
      const rows=[];
      for(let i=-2;i<""" + str(REPEATS) + """;i++){
        const start=performance.now();
        act(i);
        if(!check(i))throw Error('Incorrect interaction result');
        const sync=performance.now()-start;
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
        if(i>=0)rows.push({sync_ms:sync,two_frames_ms:performance.now()-start});
      }
      return rows;
    })()""")


def heap(dev):
    rows = dev.call("Performance.getMetrics")["metrics"]
    values = {row["name"]: row["value"] for row in rows}
    return {key: values[key] for key in ("JSHeapUsedSize", "JSHeapTotalSize", "Nodes")
            if key in values}


def measure(chrome, compare_baseline=False, compare_universe=False, *, signal_nav_only=False, controlled_cache=False):
    if controlled_cache and not signal_nav_only:
        raise ValueError("Controlled cache is restricted to focused profile")
    report = {"schema": 1, "commit": subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "version": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "environment": {"os": platform.system(), "release": platform.release(),
                        "machine": platform.machine(), "logical_cpus": os.cpu_count(),
                        "browser": subprocess.check_output([chrome, "--version"], text=True).strip(),
                        "viewport": [1440, 900], "reduced_motion": True,
                        "server": "loopback", "profile": "isolated headless"},
        "method": {"navigation_repeats": NAV_REPEATS, "interaction_repeats": REPEATS,
                   "interaction_warmups": 2, "p95_min_samples": 20,
                   "cold_cache": "cache disabled; browser already started",
                   "warm_cache": "cache enabled; one unmeasured navigation",
                   "timing_unit": "ms", "transfer_unit": "bytes"},
        "scenarios": {}}
    with tempfile.TemporaryDirectory() as tmp, serve(ROOT / "docs", controlled_cache=controlled_cache) as url:
        profile = Path(tmp) / "profile"
        profile.mkdir()
        start = time.monotonic()
        with browser_process([chrome, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                              "--disable-background-networking", "--no-first-run",
                              "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
                              "--user-data-dir=" + str(profile), "--window-size=1440,900",
                              "about:blank"], "portal-performance") as proc:
            address = wait_for(lambda: endpoint(profile), proc, 20)
            report["browser_endpoint_ms"] = round((time.monotonic()-start)*1000, 3)
            dev = DevTools(address)
            try:
                dev.call("Page.enable")
                dev.call("Network.enable")
                dev.call("Performance.enable")
                dev.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                         deviceScaleFactor=1, mobile=False)
                dev.call("Emulation.setEmulatedMedia",
                         features=[{"name":"prefers-reduced-motion","value":"reduce"}])
                dev.call("Page.addScriptToEvaluateOnNewDocument", source="""
                    window.__labErrors=0;
                    addEventListener('error',()=>window.__labErrors++,true);
                    addEventListener('unhandledrejection',()=>window.__labErrors++);
                """)
                if signal_nav_only:
                    # Reuse the same isolated browser and cleanup, but do not
                    # repeat unrelated interaction suites or alter their baseline.
                    report["profile"] = "signal-nav-controlled" if controlled_cache else "signal-nav-only"
                    report["method"] = {"navigation_repeats": NAV_REPEATS,
                                        "renderer_pairs_per_cache_mode": NAV_REPEATS,
                                        "timing_unit": "ms", "transfer_unit": "bytes"}
                    report.pop("scenarios")
                    report["signal_nav_attribution"] = paired_resource_measurement(
                        dev, proc, url, baseline_path=ROOT / "benchmarks/signal-nav-baseline.json",
                        trace_renderer=True, controlled_cache=controlled_cache, profile_details=True)
                    report["page_errors_observed"] = 0
                    return report
                for page, suffix in (("portal", "index.html"), ("ruble", "ruble/")):
                    for disabled in (True, False):
                        dev.call("Network.setCacheDisabled", cacheDisabled=disabled)
                        if not disabled:
                            navigate(dev, proc, url+suffix, page=="ruble")
                        samples = []
                        for _ in range(NAV_REPEATS):
                            samples.append(navigate(dev, proc, url+suffix, page=="ruble"))
                            ensure(dev.evaluate("window.__labErrors===0"), "Page error during navigation")
                        report["scenarios"][page+("_cache_disabled" if disabled else "_cache_enabled")] = summarize_records(samples)
                navigate(dev, proc, url+"index.html")
                report["portal_heap_before"] = heap(dev)
                dev.evaluate("(async()=>{location.hash='library';await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));if(!document.getElementById('search').getClientRects().length)throw Error('Library screen hidden');})()")
                action = """const s=document.getElementById('search');
                    s.value=i%2===0?'цифровой рубль':'';
                    s.dispatchEvent(new Event('input',{bubbles:true}));"""
                verify = """document.getElementById('resource-grid').children.length>0 &&
                    (i%2!==0 || !!document.querySelector('#resource-grid a[href="ruble/"]'))"""
                report["scenarios"]["library_search"] = summarize_records(interaction(dev, action, verify))
                dev.evaluate("(async()=>{location.hash='practice';await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));if(!document.getElementById('real-form').getClientRects().length)throw Error('Practice screen hidden');})()")
                for name, field, a, b in (
                    ("real","nominal",12,13), ("reserve","shock",30000,31000),
                    ("compound","compound-months",12,360), ("deposit","deposit-months",12,120),
                    ("loan","loan-months",12,360), ("goal","goal-months",12,360),
                    ("scenario","scenario-months",12,360)):
                    action = ("const input=document.getElementById("+json.dumps(field)+");"
                              "input.value=i%2===0?"+str(a)+":"+str(b)+";"
                              "input.dispatchEvent(new Event('input',{bubbles:true}));")
                    verify = ("!document.getElementById("+json.dumps(name+"-result")+").hidden && "
                              "document.getElementById("+json.dumps(name+"-error")+").hidden")
                    report["scenarios"]["calculator_"+name] = summarize_records(interaction(dev, action, verify))
                # New scenario has no historical baseline; keep schema-1 comparison unchanged.
                action = """const form=document.getElementById('attempt-real');
                    form.closest('details').open=true;
                    const fields=[...form.querySelectorAll('input')];
                    for(const field of fields)field.value=field.dataset.expected;
                    if(i%2!==0)fields[0].value='0';
                    form.requestSubmit();"""
                verify = """document.getElementById('attempt-real-status').dataset.state===
                    (i%2===0?'correct':'retry')"""
                report["matrix_self_check"] = summarize_records(interaction(dev, action, verify))
                dev.evaluate("document.getElementById('attempt-real').reset();document.getElementById('attempt-real').closest('details').open=false")
                report["portal_heap_after"] = heap(dev)
                ensure(dev.evaluate("window.__labErrors===0"), "Portal error during interactions")
                # Measure the deferred first open independently of the established navigation baseline.
                reader_samples = []
                dev.call("Network.setCacheDisabled", cacheDisabled=True)
                try:
                    for _ in range(NAV_REPEATS):
                        navigate(dev, proc, url+"index.html")
                        reader_samples.append(dev.evaluate("""(async()=>{
                          location.hash='library';await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                          const body=document.getElementById('reader-body'),dialog=document.getElementById('reader');
                          const read=document.querySelector('.reader-open'),close=document.getElementById('reader-close');
                          const entries=()=>performance.getEntriesByType('resource').filter(e=>new URL(e.name).pathname.endsWith('/portal/previews.mjs'));
                          const open=async()=>{
                            const start=performance.now();read.click();
                            while(body.dataset.previewState==='loading'&&performance.now()-start<5000)await new Promise(r=>requestAnimationFrame(r));
                            if(!dialog.open||body.dataset.previewState!=='ready')throw Error('Preview did not become ready');
                            const duration=performance.now()-start;
                            await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                            close.click();return duration;
                          };
                          if(entries().length!==0)throw Error('Preview loaded before opening');
                          const first=await open(),resources=entries();
                          if(resources.length!==1||resources[0].transferSize<=0)throw Error('Expected one cold preview request');
                          const reuse=await open();
                          if(entries().length!==1)throw Error('Preview requested again');
                          return {first_ready_ms:first,reuse_ready_ms:reuse,preview_transfer_bytes:resources[0].transferSize};
                        })()"""))
                        ensure(dev.evaluate("window.__labErrors===0"), "Preview error during measurement")
                finally:
                    dev.call("Network.setCacheDisabled", cacheDisabled=False)
                report["reader_deferred"] = summarize_records(reader_samples)
                navigate(dev, proc, url+"ruble/", True)
                report["ruble_heap_before"] = heap(dev)
                action = "document.getElementById('show-all').click();"
                verify = """document.getElementById('live-stage').dataset.mode===
                    (i%2===0?'overview':'start')"""
                report["scenarios"]["ruble_overview_toggle"] = summarize_records(interaction(dev, action, verify))
                # One complete route, verifying every visual step. This is a
                # single end-to-end observation, not a statistical distribution.
                report["ruble_full_route"] = dev.evaluate("""(async()=>{
                  const $=id=>document.getElementById(id);
                  const start=performance.now();
                  $('opening-start').click();
                  let steps=0;
                  for(let i=0;i<100&&$('live-stage').dataset.mode!=='final';i++){
                    if($('live-stage').dataset.mode==='focus'){
                      if(!document.querySelector('.r-chapter:not([hidden]) .research-visual'))
                        throw Error('Missing visual');
                      steps++;
                    }
                    $('r-next').click();
                    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
                  }
                  return {steps,final:$('live-stage').dataset.mode==='final',
                          duration_ms:performance.now()-start};
                })()""")
                ensure(report["ruble_full_route"]["steps"] == 30 and report["ruble_full_route"]["final"], "Incomplete research route")
                report["ruble_heap_after"] = heap(dev)
                ensure(dev.evaluate("window.__labErrors===0"), "Research error during interactions")
                report["oasis_navigation"] = navigate(dev, proc, url+"oasis/", oasis=True)
                report["oasis_heap_before"] = heap(dev)
                action = """const field=document.getElementById('oasis-exposure');
                    field.value=i%2===0?'0':'100';
                    field.dispatchEvent(new Event('input',{bubbles:true}));"""
                verify = """document.getElementById('oasis-result').dataset.exposure===
                    (i%2===0?'0':'100') && !document.getElementById('oasis-result').hidden &&
                    document.getElementById('oasis-final').textContent===document.getElementById('oasis-hold-final').textContent"""
                report["oasis_simulation"] = summarize_records(interaction(dev, action, verify))
                dev.evaluate("document.getElementById('oasis-exposure').value='50'")
                action = """const field=document.getElementById('oasis-scenario');
                    field.value=i%2===0?'growth':'decline';
                    field.dispatchEvent(new Event('change',{bubbles:true}));"""
                verify = """document.getElementById('oasis-result').dataset.scenario===
                    (i%2===0?'growth':'decline') && document.getElementById('oasis-delta').textContent.includes('-')"""
                report["oasis_scenario_switch"] = summarize_records(interaction(dev, action, verify))
                report["oasis_heap_after"] = heap(dev)
                ensure(dev.evaluate("window.__labErrors===0"), "OASIS error during interactions")
                if compare_baseline:
                    report["resource_attribution"] = paired_resource_measurement(dev, proc, url)
                    report["signal_nav_attribution"] = paired_resource_measurement(
                        dev, proc, url, baseline_path=ROOT / "benchmarks/signal-nav-baseline.json",
                        trace_renderer=False)
                if compare_universe:
                    report["universe_attribution"] = paired_resource_measurement(dev, proc, url, universe=True)
                report["page_errors_observed"] = 0
            finally:
                try:
                    dev.call("Browser.close")
                except (OSError, RuntimeError, ValueError, EOFError):
                    pass
                finally:
                    dev.close()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    pass  # The owning context enforces bounded termination.
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Optional JSON report path")
    parser.add_argument("--resource-baseline", action="store_true",
                        help="Measure the historical and current portal on the same runner")
    parser.add_argument("--universe-baseline", action="store_true",
                        help="Measure the pre-S1 universe and current route on the same runner")
    parser.add_argument("--signal-nav-only", action="store_true",
                        help="Profile SIGNAL NAV baseline and renderer without full portal suite")
    parser.add_argument("--controlled-cache", action="store_true",
                        help="Use explicit identical freshness on both focused-profile origins")
    args = parser.parse_args()
    if args.controlled_cache and not args.signal_nav_only:
        parser.error("--controlled-cache requires --signal-nav-only")
    if args.signal_nav_only and (args.resource_baseline or args.universe_baseline):
        parser.error("--signal-nav-only cannot be combined with full-suite baselines")
    chrome = next((shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")
                   if shutil.which(n)), None)
    ensure(chrome, "Chrome or Chromium required")
    report = measure(chrome, args.resource_baseline, args.universe_baseline,
                     signal_nav_only=args.signal_nav_only, controlled_cache=args.controlled_cache)
    data = json.dumps(report, ensure_ascii=False, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(data + "\n", encoding="utf-8")
    for key, marker in (("resource_attribution", "RESOURCE_ATTRIBUTION"),
                        ("universe_attribution", "UNIVERSE_ATTRIBUTION"),
                        ("signal_nav_attribution", "SIGNAL_NAV_CONTROLLED_ATTRIBUTION"
                         if args.controlled_cache else "SIGNAL_NAV_ATTRIBUTION")):
        if key not in report:
            continue
        attribution = report[key]
        summary = {"baseline_commit": attribution["baseline_commit"],
                   "current_commit": report["commit"],
                   "method": attribution["method"], "cache_modes": {}}
        if "route" in attribution:
            summary["route"] = attribution["route"]
        if "cache_policy" in attribution:
            summary["cache_policy"] = attribution["cache_policy"]
        for mode, value in attribution["cache_modes"].items():
            summary["cache_modes"][mode] = {
                "navigation": value["navigation"],
                "changed_resources": [row for row in value["differences"] if row["delta"] != 0]}
        print(marker + " " + json.dumps(summary, sort_keys=True), flush=True)
        if key == "resource_attribution" or (key == "signal_nav_attribution" and args.signal_nav_only):
            prefix = ("SIGNAL_NAV_CONTROLLED" if args.controlled_cache else "SIGNAL_NAV") if key == "signal_nav_attribution" else "PORTAL"
            phases = {"baseline_commit": attribution["baseline_commit"],
                      "current_commit": report["commit"],
                      "method": attribution["method"],
                      "cache_modes": {mode: value["phase_attribution"]
                                      for mode, value in attribution["cache_modes"].items()}}
            print(prefix + "_PHASES " + json.dumps(phases, sort_keys=True), flush=True)
            renderer = {"baseline_commit": attribution["baseline_commit"],
                        "current_commit": report["commit"],
                        "cache_modes": attribution["renderer_attribution"]}
            print(prefix + "_RENDERER " + json.dumps(renderer, sort_keys=True), flush=True)
        report = {name: value for name, value in report.items() if name != key}
    marker = ("SIGNAL_NAV_CONTROLLED_PROFILE" if args.controlled_cache else
              "SIGNAL_NAV_PROFILE" if args.signal_nav_only else "PORTAL_PERFORMANCE")
    print(marker + " " + json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
