"""Offline evidence for the first content-only rollout after architecture migration.

The caller supplies the independently approved registry byte digest (from a
fresh owner issue/artifact, not the candidate itself). No provider calls,
credentials, publication approval, or deployment authorization.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from maximus_content_scope import EVENTS, PROTECTED, SHA, blob, entry, git, require
from maximus_module_migration import SCHEDULE, bundle_measure, source_bridge
from maximus_migration_stage import MIGRATION_BYTES, MIGRATION_DIGEST

DIGEST = re.compile(r"[0-9a-f]{64}")
INPUTS = (*PROTECTED, SCHEDULE)

# Fixed first content rollout. A different registry or Worker requires a
# separately reviewed transition profile; never silently skip the gate.
RELEASE_BASE = "936e6371ff8f67a1c667952d210562636115b0cb"
RELEASE_BASE_EVENTS = "ba8786fcdf7e8e3c436bd24ef1c531fed78d0be3aada184c32bc72567af7197e"
RELEASE_EVENTS = "428ba4219c92076d6c4c640831e97727410dcf0aad75009dbbca2ac1fba65b5c"
RELEASE_MODULE = "55ee656040c497be5da80f24b94ddd766f51ccb66412cf909f6a91a6613c4352"
RELEASE_BYTES = 49137


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "EVENT_DELTA_DUPLICATE_KEY")
        result[key] = value
    return result


def invalid_constant(_):
    require(False, "EVENT_DELTA_NONFINITE")


def registry(data):
    rows = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=invalid_constant)
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
            "EVENT_DELTA_REGISTRY_REQUIRED")
    return rows


def screen_event_delta(base, target, expected_events_sha256, command=git):
    """Check exact Git inputs, not issue provenance or registry semantics."""
    require(all(isinstance(sha, str) and SHA.fullmatch(sha) for sha in (base, target))
            and base != target, "EVENT_DELTA_EXACT_COMMITS_REQUIRED")
    require(isinstance(expected_events_sha256, str) and DIGEST.fullmatch(expected_events_sha256),
            "EVENT_DELTA_APPROVED_REGISTRY_DIGEST_REQUIRED")
    # The base must still match the architecture-only migration, including
    # the original registry. Historical migration evidence is not changed.
    require(source_bridge(base, command)["status"] == "MIGRATION_SOURCE_MATCH",
            "EVENT_DELTA_BASE_BRIDGE_REQUIRED")
    require(command("cat-file", "-t", target) == b"commit\n"
            and command("merge-base", base, target).strip().decode("ascii") == base,
            "EVENT_DELTA_BASE_NOT_ANCESTOR")
    for path in INPUTS:
        require(entry(base, path, command) == entry(target, path, command),
                "EVENT_DELTA_PROTECTED_SOURCE_CHANGED:" + path)
    before, after = (blob(sha, EVENTS, command) for sha in (base, target))
    require(registry(before) != registry(after), "EVENT_DELTA_NO_SEMANTIC_CHANGE")
    digest = hashlib.sha256(after).hexdigest()
    require(digest == expected_events_sha256, "EVENT_DELTA_APPROVED_REGISTRY_MISMATCH")
    return {"status": "EVENT_DELTA_SOURCE_SCREENED", "base_sha": base, "target_sha": target,
            "protected_inputs": len(INPUTS), "base_events_sha256": hashlib.sha256(before).hexdigest(),
            "candidate_events_sha256": digest, "owner_provenance_verified": False,
            "registry_semantics_verified": False, "deployment_authorized": False}


def event_delta_evidence(base, target, expected_events_sha256, old_dir, new_dir, repeat_dir,
                         command=git, expected_candidate=None):
    result = screen_event_delta(base, target, expected_events_sha256, command)
    roots = [Path(p).resolve() for p in (old_dir, new_dir, repeat_dir)]
    require(len(set(roots)) == 3, "EVENT_DELTA_INDEPENDENT_BUILD_DIRECTORIES_REQUIRED")
    old, new, repeat = (bundle_measure(p) for p in (old_dir, new_dir, repeat_dir))
    require(old == (MIGRATION_DIGEST, MIGRATION_BYTES), "EVENT_DELTA_BASE_MODULE_MISMATCH")
    require(new == repeat, "EVENT_DELTA_TARGET_NOT_REPRODUCIBLE")
    require(new != old, "EVENT_DELTA_MODULE_UNCHANGED")
    if expected_candidate is not None:
        require(isinstance(expected_candidate, str) and DIGEST.fullmatch(expected_candidate)
                and new[0] == expected_candidate, "EVENT_DELTA_REVIEWED_MODULE_MISMATCH")
    return {**result, "status": "EVENT_DELTA_OFFLINE_BUILD_EVIDENCE",
            "base_module_sha256": old[0], "base_module_bytes": old[1],
            "candidate_module_sha256": new[0], "candidate_module_bytes": new[1],
            "repeat_module_sha256": repeat[0], "repeat_module_bytes": repeat[1],
            "candidate_digest_reviewed": expected_candidate is not None}


def release_profile(target, bundle_dir, command=git):
    """Choose the bounded offline release gate using exact Git and module bytes.

    This is not owner/source provenance or a protected deployment admission.
    New event or Worker revisions require a deliberately reviewed new profile.
    """
    require(isinstance(target, str) and SHA.fullmatch(target)
            and command("cat-file", "-t", target) == b"commit\n"
            and command("merge-base", RELEASE_BASE, target).strip().decode("ascii") == RELEASE_BASE,
            "EVENT_RELEASE_LINEAGE_REQUIRED")
    require(hashlib.sha256(blob(RELEASE_BASE, EVENTS, command)).hexdigest() == RELEASE_BASE_EVENTS,
            "EVENT_RELEASE_BASE_REGISTRY_REQUIRED")
    digest = hashlib.sha256(blob(target, EVENTS, command)).hexdigest()
    if digest == RELEASE_BASE_EVENTS:
        require(source_bridge(target, command)["status"] == "MIGRATION_SOURCE_MATCH",
                "EVENT_RELEASE_BASE_SOURCE_REQUIRED")
        require(bundle_measure(bundle_dir) == (MIGRATION_DIGEST, MIGRATION_BYTES),
                "EVENT_RELEASE_BASE_MODULE_REQUIRED")
        return "restored"
    require(digest == RELEASE_EVENTS, "EVENT_RELEASE_UNREVIEWED_REGISTRY")
    screen_event_delta(RELEASE_BASE, target, RELEASE_EVENTS, command)
    require(bundle_measure(bundle_dir) == (RELEASE_MODULE, RELEASE_BYTES),
            "EVENT_RELEASE_CANDIDATE_MODULE_REQUIRED")
    return "event-236"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--expected-events-sha256", required=True)
    parser.add_argument("--old-bundle", required=True)
    parser.add_argument("--new-bundle", required=True)
    parser.add_argument("--repeat-bundle", required=True)
    parser.add_argument("--expected-candidate-sha256")
    args = parser.parse_args()
    try:
        result = event_delta_evidence(args.base, args.target, args.expected_events_sha256,
                                     args.old_bundle, args.new_bundle, args.repeat_bundle,
                                     expected_candidate=args.expected_candidate_sha256)
    except Exception:
        print("MAXIMUS_EVENT_DELTA_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("MAXIMUS_EVENT_DELTA", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
