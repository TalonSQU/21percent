"""Protected main-only U02 readback; no upload, activation, probes or webhook writes."""
import argparse
import json
import os
import re
from pathlib import Path

from maximus_deploy import Cloudflare, WORKER, REPO, SHA, require, check_context
from maximus_live_entry import owner_run, bundle_bytes
from maximus_live_snapshot import (ACCEPTED_SHA, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT,
                                   read_accepted_snapshot, reviewed_windows)
from maximus_live_stage import PREVIOUS, CANDIDATE_DIGEST
from maximus_module_migration import bundle_measure
from maximus_version_safety import INITIAL_VERSION, module_digest
from maximus_activate import VERSIONS, DEPLOYMENTS
from maximus_stage_transport import read_telegram_state
from repository_maintenance import api, git

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "maximus-live-snapshot.yml"
ENVIRONMENT = "maximus-readonly"
CONFIRMATION = "READ_MAXIMUS_ACCEPTED_STATE"
VERSION = "0.2.10"
ACCEPTED_BYTES = 61947


def verify_environment(owner, request=api):
    path = "environments/" + ENVIRONMENT
    profile = request(path)
    require(profile.get("name") == ENVIRONMENT
            and profile.get("deployment_branch_policy") ==
                {"protected_branches": False, "custom_branch_policies": True},
            "SNAPSHOT_ENVIRONMENT_POLICY_REQUIRED")
    rules = profile.get("protection_rules")
    require(isinstance(rules, list), "SNAPSHOT_ENVIRONMENT_RULES_REQUIRED")
    reviewers = [rule for rule in rules if rule.get("type") == "required_reviewers"]
    require(len(reviewers) == 1 and reviewers[0].get("prevent_self_review") is False,
            "SNAPSHOT_OWNER_REVIEW_REQUIRED")
    members = reviewers[0].get("reviewers")
    require(isinstance(members, list) and len(members) == 1
            and members[0].get("type") == "User"
            and (members[0].get("reviewer") or {}).get("id") == owner["id"]
            and (members[0].get("reviewer") or {}).get("login") == owner["login"],
            "SNAPSHOT_OWNER_REVIEW_REQUIRED")
    policies = request(path + "/deployment-branch-policies", per_page=100)
    rows = policies.get("branch_policies")
    require(policies.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and rows[0].get("name") == "main" and rows[0].get("type") == "branch",
            "SNAPSHOT_MAIN_ONLY_ENVIRONMENT_REQUIRED")
    return True


def admit(env, *, request=api, command=git, version=None, ci=check_context):
    sha = env.get("EXPECTED_SHA", "")
    rid = env.get("GITHUB_RUN_ID", "")
    version = (ROOT / "VERSION").read_text().strip() if version is None else version
    require(version == VERSION and isinstance(sha, str) and SHA.fullmatch(sha)
            and env.get("GITHUB_ACTIONS") == "true"
            and env.get("GITHUB_REPOSITORY") == REPO and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_SHA") == env.get("GITHUB_WORKFLOW_SHA") == sha
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and env.get("SNAPSHOT_CONFIRMATION") == CONFIRMATION
            and isinstance(rid, str) and re.fullmatch(r"[1-9][0-9]{0,19}", rid),
            "TRUSTED_SNAPSHOT_WORKFLOW_REQUIRED")
    require(command("rev-parse", "HEAD") == sha, "SNAPSHOT_CHECKOUT_MISMATCH")
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("state") == "active"
            and wf.get("path") == ".github/workflows/" + WORKFLOW, "SNAPSHOT_WORKFLOW_NOT_VERIFIED")
    run = request("actions/runs/" + rid)
    require(owner_run(run, sha, WORKFLOW, owner, first=False)
            and run.get("id") == int(rid) and run.get("workflow_id") == wid,
            "SNAPSHOT_OWNER_RUN_REQUIRED")
    require(verify_environment(owner, request) is True, "SNAPSHOT_ENVIRONMENT_REQUIRED")
    require(ACCEPTED_SHA in command("rev-list", "--first-parent", sha).splitlines()
            and command("show", ACCEPTED_SHA + ":VERSION") == "0.2.0",
            "SNAPSHOT_ACCEPTED_HISTORY_REQUIRED")
    tag = request("git/ref/tags/v0.2.0").get("object") or {}
    tag_sha = tag.get("sha")
    require(tag.get("type") == "tag" and isinstance(tag_sha, str)
            and SHA.fullmatch(tag_sha) and tag_sha != ACCEPTED_SHA,
            "SNAPSHOT_ACCEPTED_TAG_REQUIRED")
    obj = request("git/tags/" + tag_sha)
    require(obj.get("sha") == tag_sha and obj.get("tag") == "v0.2.0"
            and (obj.get("object") or {}).get("type") == "commit"
            and (obj.get("object") or {}).get("sha") == ACCEPTED_SHA,
            "SNAPSHOT_ACCEPTED_TAG_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(run_id) is int and run_id > 0 for run_id in runs),
            "SNAPSHOT_EXACT_CI_REQUIRED")
    current_tag = request("git/ref/tags/v" + VERSION).get("object") or {}
    require(request("branches/main").get("commit", {}).get("sha") == sha
            and current_tag.get("type") == "commit" and current_tag.get("sha") == sha,
            "SNAPSHOT_SOURCE_CHANGED")
    return True


def read_path(path):
    allowed = {DEPLOYMENTS + "?per_page=1", DEPLOYMENTS + "/" + ACCEPTED_DEPLOYMENT,
               VERSIONS.rstrip("/") + "?page=1&per_page=20", "subdomain",
               "scripts/" + WORKER + "/settings", "scripts/" + WORKER + "/subdomain"}
    allowed |= {VERSIONS.rstrip("/") + "/" + uid + "?include=modules"
                for uid in (INITIAL_VERSION, PREVIOUS, ACCEPTED_VERSION)}
    require(isinstance(path, str) and (path in allowed or re.fullmatch(
        r"workers\?page=(?:[1-9]|[1-9][0-9]|100)&per_page=100&order_by=name&order=asc", path)),
        "SNAPSHOT_READ_PATH_REFUSED")
    return path


def verify_bytes(data):
    require(len(data) == ACCEPTED_BYTES and module_digest(data) == CANDIDATE_DIGEST,
            "SNAPSHOT_ACCEPTED_BYTES_REQUIRED")
    return data


def prepare(bundle, output):
    digest, size = bundle_measure(bundle)
    require(digest == CANDIDATE_DIGEST and size == ACCEPTED_BYTES, "SNAPSHOT_ACCEPTED_BYTES_REQUIRED")
    data = verify_bytes(bundle_bytes(bundle))
    with Path(output).open("xb") as stream:
        stream.write(data)


def read_module(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "SNAPSHOT_MODULE_FILE_REQUIRED")
    with path.open("rb") as stream:
        return verify_bytes(stream.read(ACCEPTED_BYTES + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--prepare", metavar="BUNDLE_DIR")
    mode.add_argument("--module-file")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.prepare:
        require(args.output, "SNAPSHOT_OUTPUT_REQUIRED")
        prepare(args.prepare, args.output)
        print("MAXIMUS_SNAPSHOT_MODULE_VERIFIED", flush=True)
        return
    require(not args.output, "SNAPSHOT_OUTPUT_NOT_ALLOWED")
    admission = lambda: admit(os.environ)
    admission()
    if args.gate:
        reviewed_windows()
        print("MAXIMUS_SNAPSHOT_GATE_PASS", flush=True)
        return
    data = read_module(args.module_file)
    cf = Cloudflare(os.environ.get("MAXIMUS_READONLY_ACCOUNT_ID", ""),
                    os.environ.get("MAXIMUS_READONLY_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(os.environ.get("MAXIMUS_READONLY_BOT_TOKEN", ""),
                                   cf.opener, registered_profile=True)
    result = read_accepted_snapshot(lambda path: cf.read(read_path(path)), telegram, admission, data)
    result["verified_main_sha"] = os.environ["EXPECTED_SHA"]
    print("MAXIMUS_LIVE_SNAPSHOT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("MAXIMUS_LIVE_SNAPSHOT_REFUSED", flush=True)
        raise SystemExit(1) from None
