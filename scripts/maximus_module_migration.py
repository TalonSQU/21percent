"""Offline bridge from accepted 0.2.0 to the extracted schedule module.

A source match or a reproducible bundle is not deployment authorization.
The caller must build from the exact commits in isolated CI directories.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from maximus_content_scope import BASELINE, CONTENT, EVENTS, PROTECTED, SHA, blob, entry, git, require
from maximus_live_stage import CANDIDATE_DIGEST
from maximus_version_safety import MAX_MODULE_BYTES, module_digest

COMMAND = "bot/command-core.mjs"
SCHEDULE = "docs/portal/event-schedule.mjs"
OLD_IMPORT = b"../docs/portal/content.mjs"
NEW_IMPORT = b"../docs/portal/event-schedule.mjs"
START = b"// Event schedule:"
END = b"export const researchPublications = ["


def source_bridge(target, command=git):
    require(isinstance(target, str) and SHA.fullmatch(target), "EXACT_TARGET_REQUIRED")
    for sha in (BASELINE, target):
        require(command("cat-file", "-t", sha) == b"commit\n", "COMMIT_OBJECT_REQUIRED")
    require(command("merge-base", BASELINE, target).strip().decode("ascii") == BASELINE,
            "BASE_NOT_ANCESTOR")
    for path in (*PROTECTED, EVENTS):
        if path != COMMAND:
            require(entry(BASELINE, path, command) == entry(target, path, command),
                    "BRIDGE_PROTECTED_CHANGED:" + path)
    old_command = blob(BASELINE, COMMAND, command)
    require(old_command.count(OLD_IMPORT) == 1, "BRIDGE_IMPORT_NOT_UNIQUE")
    require(old_command.replace(OLD_IMPORT, NEW_IMPORT) == blob(target, COMMAND, command),
            "BRIDGE_COMMAND_CHANGED")
    old_content = blob(BASELINE, CONTENT, command)
    require(old_content.count(START) == old_content.count(END) == 1, "BRIDGE_BOUNDARY_INVALID")
    i, j = old_content.index(START), old_content.index(END)
    require(i < j, "BRIDGE_BOUNDARY_INVALID")
    schedule = blob(target, SCHEDULE, command)
    require(old_content[i:j] == schedule, "BRIDGE_SCHEDULE_CHANGED")
    return {"base_sha": BASELINE, "target_sha": target,
            "schedule_sha256": hashlib.sha256(schedule).hexdigest(),
            "unchanged_inputs": len(PROTECTED),
            "status": "MIGRATION_SOURCE_MATCH", "deployment_authorized": False}


def bundle_measure(directory):
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink(), "BUNDLE_DIRECTORY_REQUIRED")
    # Wrangler emits a single uploadable JS module, plus optional sourcemaps
    # and README. Reject every other entry; never silently ignore externals.
    entries = list(root.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in entries), "BUNDLE_ENTRY_INVALID")
    modules = [p for p in entries if p.suffix in (".js", ".mjs")]
    require(len(modules) == 1, "BUNDLE_MODULE_SET_MISMATCH")
    module = modules[0]
    require(all(p == module or p.name in (module.name + ".map", "README.md") for p in entries),
            "BUNDLE_ADDITIONAL_MODULE")
    with module.open("rb") as stream:
        data = stream.read(MAX_MODULE_BYTES + 1)
    return module_digest(data), len(data)


def bundle_digest(directory):
    return bundle_measure(directory)[0]


def evidence(target, old_dir, new_dir, repeat_dir, command=git, expected_candidate=None):
    result = source_bridge(target, command)
    roots = [Path(p).resolve() for p in (old_dir, new_dir, repeat_dir)]
    require(len(set(roots)) == 3, "INDEPENDENT_BUILD_DIRECTORIES_REQUIRED")
    (old, old_bytes), (new, new_bytes), (repeat, repeat_bytes) = (
        bundle_measure(p) for p in (old_dir, new_dir, repeat_dir))
    require(old == CANDIDATE_DIGEST, "ACCEPTED_BASE_DIGEST_MISMATCH")
    require(new == repeat, "TARGET_NOT_REPRODUCIBLE")
    if expected_candidate is not None:
        require(isinstance(expected_candidate, str) and len(expected_candidate) == 64
                and all(ch in "0123456789abcdef" for ch in expected_candidate),
                "EXPECTED_CANDIDATE_DIGEST_INVALID")
        require(new == expected_candidate, "REVIEWED_CANDIDATE_DIGEST_MISMATCH")
    return {**result, "status": "MIGRATION_OFFLINE_BUILD_EVIDENCE",
            "accepted_module_sha256": old, "candidate_module_sha256": new,
            "candidate_repeat_sha256": repeat, "byte_identical": old == new,
            "accepted_module_bytes": old_bytes, "candidate_module_bytes": new_bytes,
            "candidate_repeat_bytes": repeat_bytes,
            "deployment_authorized": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True)
    parser.add_argument("--old-bundle", required=True)
    parser.add_argument("--new-bundle", required=True)
    parser.add_argument("--repeat-bundle", required=True)
    parser.add_argument("--expected-candidate-sha256")
    args = parser.parse_args()
    try:
        result = evidence(args.target, args.old_bundle, args.new_bundle, args.repeat_bundle,
                          expected_candidate=args.expected_candidate_sha256)
    except Exception:
        print("MAXIMUS_MIGRATION_EVIDENCE_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("MAXIMUS_MIGRATION_EVIDENCE", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
