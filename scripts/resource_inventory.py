#!/usr/bin/env python3
"""Read-only, bounded inventory. No raw paths, deletion or content scanning."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time

from project_state import git, snapshot

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("tracked", "local_private", "cache", "visual_artifacts", "other")
MAX_ENTRIES = 100_000
MAX_SECONDS = 10

# Canonical tracked root contract; change only for reviewed architecture needs.
ROOT_FILES = frozenset({
    ".gitattributes", ".gitignore", "AGENTS.md", "CHANGELOG.md",
    "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "PROJECT_STATE.md", "README.md",
    "ROADMAP.md", "SECURITY.md", "VERSION", "package-lock.json", "package.json",
    "wrangler.jsonc",
})
ROOT_DIRS = frozenset({
    ".github", "assets", "benchmarks", "bot", "design", "docs", "events",
    "practice", "projects", "releases", "reports", "research", "scripts",
})
# Local-only exceptions are not permission to track or delete anything.
LOCAL_DIRS = frozenset({"local", "private", ".cache", "__pycache__", "visual-qa",
                        "node_modules", ".wrangler", ".idea", ".vscode"})
LOCAL_FILES = frozenset({".env", ".dev.vars", ".DS_Store", "Thumbs.db"})


def tracked_root_violations(paths):
    """Count paths outside the canonical layout, including tracked local exceptions."""
    return sum(1 for path in set(paths) if not (
        path.partition("/")[0] in ROOT_DIRS if "/" in path else path in ROOT_FILES
    ))


def tracked_ignore_violations(root):
    """Count indexed paths matching the repository root .gitignore only.

    Do not use global or .git/info exclusions, print path names, or inspect
    the contents of the matched files. This is a layout gate, not a secret scan.
    """
    matches = git(root, "ls-files", "-c", "-i", "-z", "--exclude-from=.gitignore")
    return len({path for path in matches.split(b"\0") if path})


def root_entry_kind(name, info):
    """Classify one immediate root entry without opening it or emitting its name."""
    if is_link(info):
        return "unexpected"
    if stat.S_ISDIR(info.st_mode):
        if name in ROOT_DIRS:
            return "canonical"
        if name in LOCAL_DIRS:
            return "local_only"
    elif stat.S_ISREG(info.st_mode):
        if name in ROOT_FILES:
            return "canonical"
        if (name in LOCAL_FILES or name.startswith(".dev.vars.")
                or (name.startswith(".env.") and name != ".env.example")):
            return "local_only"
    return "unexpected"


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) &
        getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def category(relative, tracked):
    if relative in tracked:
        return "tracked"
    parts = relative.split("/")
    if any(p in {"local", "private"} for p in parts):
        return "local_private"
    if any(p in {".cache", "__pycache__", "node_modules"} for p in parts) or relative.endswith(".pyc"):
        return "cache"
    if "visual-qa" in parts:
        return "visual_artifacts"
    return "other"


def scan(root, tracked, max_entries=MAX_ENTRIES, max_seconds=MAX_SECONDS):
    deadline = time.monotonic() + max_seconds
    counts = {name: {"files": 0, "logical_bytes": 0} for name in CATEGORIES}
    result = {"categories": counts, "entries": 0, "skipped_links": 0,
              "skipped_special": 0, "errors": 0, "limit_reached": False,
              "root_entries": {"canonical": 0, "local_only": 0, "unexpected": 0}}
    stack = [(Path(root), "")]
    while stack and not result["limit_reached"]:
        directory, prefix = stack.pop()
        try:
            info = directory.lstat()
            if is_link(info):
                result["skipped_links"] += 1
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    if result["entries"] >= max_entries or time.monotonic() >= deadline:
                        result["limit_reached"] = True
                        break
                    if not prefix and entry.name == ".git":
                        continue
                    result["entries"] += 1
                    relative = prefix + entry.name
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if not prefix:
                            result["root_entries"][root_entry_kind(entry.name, info)] += 1
                        if is_link(info):
                            result["skipped_links"] += 1
                        elif stat.S_ISDIR(info.st_mode):
                            stack.append((Path(entry.path), relative + "/"))
                        elif stat.S_ISREG(info.st_mode):
                            group = counts[category(relative, tracked)]
                            group["files"] += 1
                            group["logical_bytes"] += info.st_size
                        else:
                            result["skipped_special"] += 1
                    except OSError:
                        result["errors"] += 1
        except OSError:
            result["errors"] += 1
    result["complete"] = not result["limit_reached"] and result["errors"] == 0
    return result


def inventory(root):
    root = Path(root).resolve()
    state = snapshot(root)
    tracked = {os.fsdecode(p) for p in git(root, "ls-files", "-z").split(b"\0") if p}
    blobs = []
    for line in git(root, "ls-tree", "-r", "-l", "-z", state["head"]).split(b"\0"):
        if line:
            _, kind, _, size = line.split(b"\t", 1)[0].split()
            if kind == b"blob":
                blobs.append(int(size))
    objects = {}
    allowed = {"count", "size", "in-pack", "packs", "size-pack",
               "prune-packable", "garbage", "size-garbage"}
    for line in git(root, "count-objects", "-v").decode("utf-8", errors="replace").splitlines():
        key, sep, value = line.partition(": ")
        if sep and key in allowed:
            objects[key] = int(value)
    if set(objects) != allowed:
        raise ValueError("Incomplete object inventory")
    working = scan(root, tracked)
    if git(root, "rev-parse", "HEAD").decode("ascii").strip() != state["head"]:
        raise ValueError("HEAD moved during inventory")
    disk = shutil.disk_usage(root)
    return {"schema": 1, "head": state["head"], "version": state["version"],
            "head_blobs": len(blobs), "head_blob_bytes": sum(blobs),
            "index_paths": len(tracked), "worktrees": state["worktrees"],
            "tracked_root_violations": tracked_root_violations(tracked),
            "tracked_ignore_violations": tracked_ignore_violations(root),
            "git_objects": objects, "git_size_unit": "KiB",
            "worktree": working, "disk_total_bytes": disk.total,
            "disk_free_bytes": disk.free}


def main():
    try:
        data = inventory(ROOT)
        print(json.dumps(data, sort_keys=True), flush=True)
        return 0 if data["worktree"]["complete"] else 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
