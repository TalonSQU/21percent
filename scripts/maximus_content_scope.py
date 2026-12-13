"""Offline U01 source-scope screen. Not release or deployment authorization."""
import argparse
import hashlib
import json
import re
import subprocess

SHA = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(rb"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\n?")
PROTECTED = (
    "bot/cloudflare-worker.mjs", "bot/command-core.mjs",
    "bot/webhook-core.mjs", "bot/delivery-ledger.mjs",
    "wrangler.jsonc", "package.json", "package-lock.json",
    "docs/portal/ecosystem.json", "docs/portal/maximus.json",
    "docs/portal/easter-eggs.json",
)
EVENTS = "docs/portal/events.json"
CONTENT = "docs/portal/content.mjs"
BASELINE = "f7ae11f0a916d169c7cacb85ae5fd2d8d8dcdfe7"


class ScopeError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise ScopeError(reason)


def git(*args):
    return subprocess.check_output(["git", *args], timeout=30)


def entry(commit, path, command=git):
    raw = command("ls-tree", "-z", commit, "--", path)
    match = re.fullmatch(rb"100644 blob ([0-9a-f]{40})\t" + re.escape(path.encode()) + rb"\x00", raw)
    require(match is not None, "SOURCE_ENTRY_INVALID:" + path)
    return match.group(1).decode("ascii")


def blob(commit, path, command=git):
    oid = entry(commit, path, command)
    data = command("cat-file", "blob", oid)
    require(len(data) <= 2_000_000, "SOURCE_SIZE_LIMIT:" + path)
    # Bind read bytes to the actual Git blob identity, not merely a filename.
    require(hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest() == oid,
            "SOURCE_BLOB_MISMATCH:" + path)
    return data


def normalized_content(data, version):
    require(VERSION.fullmatch(version) is not None, "VERSION_INVALID")
    declaration = b"export const VERSION = '" + version.rstrip(b"\n") + b"';"
    first, sep, rest = data.partition(b"\n")
    require(sep and first == declaration, "CONTENT_VERSION_MISMATCH")
    return rest


def screen(base, target, command=git):
    require(all(isinstance(x, str) and SHA.fullmatch(x) for x in (base, target)),
            "EXACT_COMMIT_REQUIRED")
    for sha in (base, target):
        require(command("cat-file", "-t", sha) == b"commit\n", "COMMIT_OBJECT_REQUIRED")
    require(command("merge-base", base, target).strip().decode("ascii") == base,
            "BASE_NOT_ANCESTOR")
    for path in PROTECTED:
        require(entry(base, path, command) == entry(target, path, command),
                "PROTECTED_SOURCE_CHANGED:" + path)
    old = normalized_content(blob(base, CONTENT, command), blob(base, "VERSION", command))
    new = normalized_content(blob(target, CONTENT, command), blob(target, "VERSION", command))
    require(old == new, "CONTENT_LOGIC_CHANGED")
    before, after = (blob(sha, EVENTS, command) for sha in (base, target))
    # Schema, owner provenance and semantic lifecycle are separate U01 gates.
    for data in (before, after):
        require(isinstance(json.loads(data), list), "EVENTS_ARRAY_REQUIRED")
    return {"status": "SOURCE_SCOPE_SCREENED", "base_sha": base, "target_sha": target,
            "event_bytes_changed": before != after,
            "events_sha256": hashlib.sha256(after).hexdigest(),
            "deployment_authorized": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=BASELINE)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    try:
        result = screen(args.base, args.target)
    except (ScopeError, subprocess.SubprocessError, ValueError, UnicodeError) as exc:
        # Never print arbitrary external input or file contents.
        print("MAXIMUS_CONTENT_SCOPE_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("MAXIMUS_CONTENT_SCOPE", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
