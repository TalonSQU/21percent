#!/usr/bin/env python3
"""Exercise the committed recovery instructions in an isolated shallow clone."""
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from project_state import git, snapshot

ROOT = Path(__file__).resolve().parents[1]


def run(root, *args, timeout=30):
    return subprocess.check_output(args, cwd=root, stderr=subprocess.DEVNULL,
                                   text=True, encoding="utf-8", timeout=timeout)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def main():
    start = time.monotonic()
    try:
        source = snapshot(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "fresh"
            run(ROOT, "git", "clone", "--quiet", "--no-local", "--depth=1",
                "--no-tags", "--single-branch", "--", str(ROOT), str(fresh), timeout=60)
            require(git(fresh, "rev-parse", "HEAD").decode().strip() == source["head"],
                    "Clone HEAD mismatch")
            require(git(fresh, "rev-parse", "--is-shallow-repository").strip() == b"true",
                    "Expected shallow clone")
            checkpoint = (fresh / "PROJECT_STATE.md").read_text(encoding="utf-8")
            goals = re.findall(r"^## Активная цель ([A-Z][A-Z0-9-]+)\s*$", checkpoint, re.M)
            require(len(goals) == 1, "Expected one active checkpoint goal")
            require("PROJECT_STATE.md" in (fresh / "AGENTS.md").read_text(encoding="utf-8"),
                    "Recovery instruction missing")
            restored = json.loads(run(fresh, sys.executable, "-B", "scripts/project_state.py"))
            require(restored["head"] == source["head"] and
                    restored["version"] == source["head_version"] and
                    restored["version_matches_head"] and restored["worktrees"] == 1 and
                    restored["tracked_changes"] == 0 and restored["untracked_entries"] == 0,
                    "Unexpected restored state")
            require(not (fresh / "local").exists() and not (fresh / "private").exists(),
                    "Unexpected private directory in clone")
            baseline = json.loads((fresh / "benchmarks/portal-baseline.json").read_text(encoding="utf-8"))
            require(baseline["report"]["schema"] == 1 and baseline["provenance"]["run_id"] == 46628780680,
                    "Baseline missing")
            resources = json.loads(run(fresh, sys.executable, "-B", "scripts/resource_inventory.py"))
            require(resources["head"] == restored["head"] and resources["worktree"]["complete"],
                    "Resource inventory incomplete")
            require(resources["tracked_root_violations"] == 0 and
                    resources["tracked_ignore_violations"] == 0 and
                    resources["worktree"]["root_entries"]["unexpected"] == 0 and
                    resources["worktree"]["root_entries"]["local_only"] == 0,
                    "Unexpected root layout in isolated clean clone")
            require(git(fresh, "status", "--porcelain=v1", "-z") == b"", "Restore changed checkout")
            evidence = {"schema": 1, "status": "PASS", "head": restored["head"],
                        "version": restored["version"], "goal": goals[0],
                        "clone": "shallow no-local no-tags",
                        "head_blobs": resources["head_blobs"],
                        "head_blob_bytes": resources["head_blob_bytes"],
                        "git_objects": resources["git_objects"],
                        "worktree": resources["worktree"],
                        "source_tag_check": "not tested by shallow clone"}
        require(not Path(tmp).exists(), "Temporary clone not removed")
        evidence["duration_ms"] = round((time.monotonic()-start)*1000, 3)
        print("PROJECT_RECOVERY " + json.dumps(evidence, sort_keys=True), flush=True)
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "FAIL", "error": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
