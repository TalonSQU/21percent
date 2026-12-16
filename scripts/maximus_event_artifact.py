"""Prepare and verify the exact first event release module pair.

Offline only, trusted checkout and fresh isolated build/transfer directories.
No provider credentials, staging call, activation or authorization.
"""
import argparse
from pathlib import Path

from event_outcome_prepare import check_checkout, ROOT
from maximus_content_scope import git
from maximus_deploy import require
from maximus_event_delta import (RELEASE_BASE, RELEASE_EVENTS, RELEASE_MODULE,
    RELEASE_BYTES, MIGRATION_DIGEST, MIGRATION_BYTES, event_delta_evidence,
    release_profile)
from maximus_module_migration import bundle_measure
from maximus_migration_entry import checked_bytes

FILES = {"restored-module.bin": (MIGRATION_DIGEST, MIGRATION_BYTES),
         "event-module.bin": (RELEASE_MODULE, RELEASE_BYTES)}


def read_pair(directory):
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink()
            and {p.name for p in root.iterdir()} == set(FILES),
            "EVENT_ARTIFACT_SET_REQUIRED")
    return tuple(checked_bytes(root / name, digest, size)
                 for name, (digest, size) in FILES.items())


def module_bytes(directory, expected):
    digest, size = expected
    require(bundle_measure(directory) == expected, "EVENT_ARTIFACT_BUNDLE_REQUIRED")
    root = Path(directory)
    modules = [p for p in root.iterdir() if p.suffix in (".js", ".mjs")]
    require(len(modules) == 1, "EVENT_ARTIFACT_MODULE_REQUIRED")
    return checked_bytes(modules[0], digest, size)


def prepare_pair(target, old, new, repeat, output, command=git):
    require(release_profile(target, new, command) == "event-236",
            "EVENT_ARTIFACT_RELEASE_PROFILE_REQUIRED")
    evidence = event_delta_evidence(RELEASE_BASE, target, RELEASE_EVENTS,
                                    old, new, repeat, command,
                                    expected_candidate=RELEASE_MODULE)
    require(evidence["candidate_digest_reviewed"] is True
            and evidence["deployment_authorized"] is False
            and evidence["candidate_module_bytes"] == RELEASE_BYTES
            and evidence["repeat_module_sha256"] == RELEASE_MODULE
            and evidence["base_module_bytes"] == MIGRATION_BYTES,
            "EVENT_ARTIFACT_BUILD_EVIDENCE_REQUIRED")
    restored = module_bytes(old, FILES["restored-module.bin"])
    candidate = module_bytes(new, FILES["event-module.bin"])
    require(module_bytes(repeat, FILES["event-module.bin"]) == candidate,
            "EVENT_ARTIFACT_REPEAT_BYTES_REQUIRED")
    root = Path(output)
    resolved = root.resolve()
    inputs = [Path(p).resolve() for p in (old, new, repeat)]
    require(not root.is_symlink()
            and all(resolved != p and p not in resolved.parents for p in inputs)
            and ROOT != resolved and ROOT not in resolved.parents,
            "EVENT_ARTIFACT_OUTPUT_REQUIRED")
    root.mkdir(exist_ok=False)
    for name, data in zip(FILES, (restored, candidate)):
        with (root / name).open("xb") as stream:
            stream.write(data)
    result = read_pair(root)
    require(result == (restored, candidate), "EVENT_ARTIFACT_READBACK_REQUIRED")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--old-bundle", required=True)
    parser.add_argument("--new-bundle", required=True)
    parser.add_argument("--repeat-bundle", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        check_checkout(args.target)
        prepare_pair(args.target, args.old_bundle, args.new_bundle,
                     args.repeat_bundle, args.output)
        check_checkout(args.target)
    except Exception:
        print("MAXIMUS_EVENT_ARTIFACT_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("MAXIMUS_EVENT_ARTIFACT_VERIFIED", flush=True)


if __name__ == "__main__":
    main()
