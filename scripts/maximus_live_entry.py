"""Trusted main-only prepublication admission and first live upload.
No release tag needed here: creating that tag requires independent acceptance.
"""
import argparse
import json
import os
import re
from pathlib import Path
from maximus_deploy import REPO, SHA, Refuse, require, exact_pass, WORKFLOWS, validate_config
from repository_maintenance import api, git
from maximus_live_stage import CANDIDATE_DIGEST, PREVIOUS, stage_live_once
from maximus_stage_transport import StagingCloudflare, read_telegram_state
from maximus_version_safety import MAX_MODULE_BYTES, module_digest

ROOT = Path(__file__).resolve().parents[1]
BASE = "8bd830888cb0c0a6005f85845652fc3225a459b1"
STAGE = "maximus-live-stage.yml"
ACTIVATE = "maximus-live-activate.yml"
ACCEPT = "release-020-acceptance.yml"
CONFIRMATIONS = {STAGE: "STAGE_MAXIMUS_LIVE_ONCE", ACTIVATE: "ACTIVATE_MAXIMUS_LIVE_ONCE",
                 ACCEPT: "ACCEPT_RELEASE_020"}
# Schema, durable storage, runtime and dependency inputs must stay identical.
PROTECTED = ("wrangler.jsonc", "bot/cloudflare-worker.mjs", "bot/delivery-ledger.mjs",
             "bot/webhook-core.mjs", "package.json", "package-lock.json")


def owner_run(run, sha, path, owner, *, completed=False, first=True):
    uid = owner.get("id")
    return (isinstance(run, dict) and type(uid) is int and uid > 0
            and owner.get("login") == REPO.split("/")[0]
            and type(run.get("id")) is int and run["id"] > 0
            and run.get("head_sha") == sha and run.get("head_branch") == "main"
            and run.get("event") == "workflow_dispatch"
            and run.get("path") == ".github/workflows/" + path
            and type(run.get("run_attempt")) is int and run["run_attempt"] == 1
            and (not first or (type(run.get("run_number")) is int and run["run_number"] == 1))
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO
            and all((run.get(key) or {}).get("id") == uid
                    and (run.get(key) or {}).get("login") == owner["login"]
                    for key in ("actor", "triggering_actor"))
            and (run.get("status"), run.get("conclusion")) ==
                (("completed", "success") if completed else ("in_progress", None)))


def admit(env, workflow, *, request=api, command=git, ci=exact_pass, version=None):
    sha = env.get("EXPECTED_SHA", "")
    rid = env.get("GITHUB_RUN_ID", "")
    first = workflow != ACCEPT
    require(workflow in CONFIRMATIONS and isinstance(sha, str) and SHA.fullmatch(sha)
            and env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_SHA") == env.get("GITHUB_WORKFLOW_SHA") == sha
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + workflow + "@refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and (not first or env.get("GITHUB_RUN_NUMBER") == "1")
            and isinstance(rid, str) and re.fullmatch(r"[1-9][0-9]{0,19}", rid)
            and env.get("LIVE_CONFIRMATION") == CONFIRMATIONS[workflow],
            "TRUSTED_LIVE_WORKFLOW_REQUIRED")
    rid = int(rid)
    require((version if version is not None else (ROOT / "VERSION").read_text().strip()) == "0.2.0"
            and command("rev-parse", "HEAD") == sha
            and command("rev-list", "--parents", "-n", "1", sha).split() == [sha, BASE],
            "EXACT_PREPUBLICATION_SOURCE_REQUIRED")
    for path in PROTECTED:
        require(command("ls-tree", BASE, "--", path) == command("ls-tree", sha, "--", path)
                and command("ls-tree", BASE, "--", path), "LIVE_PROTECTED_SOURCE_CHANGED")
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + workflow)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("state") == "active"
            and wf.get("path") == ".github/workflows/" + workflow, "LIVE_WORKFLOW_NOT_VERIFIED")
    if first:
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid and rows[0].get("run_number") == 1,
                "LIVE_HISTORY_REQUIRES_REVIEW")
    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, workflow, owner, first=first)
                and run.get("id") == rid and run.get("workflow_id") == wid,
                "LIVE_RUN_NOT_VERIFIED")
        require(request("branches/main").get("commit", {}).get("sha") == sha
                and request("git/ref/tags/v0.1.99").get("object") == {"type": "commit", "sha": BASE,
                    "url": "https://api.github.com/repos/" + REPO + "/git/commits/" + BASE}
                and request("git/matching-refs/tags/v0.2.0") == [],
                "LIVE_SOURCE_OR_TAG_CHANGED")
    boundary()
    for path in WORKFLOWS:
        ci(sha, path, request)
    boundary()
    return True


def bundle_bytes(directory):
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink(), "LIVE_BUNDLE_REQUIRED")
    rows = [p for p in root.iterdir() if p.suffix in (".js", ".mjs")]
    require(len(rows) == 1 and rows[0].is_file() and not rows[0].is_symlink(), "LIVE_BUNDLE_REQUIRED")
    with rows[0].open("rb") as f:
        data = f.read(MAX_MODULE_BYTES + 1)
    require(module_digest(data) == CANDIDATE_DIGEST, "LIVE_CANDIDATE_DIGEST_MISMATCH")
    return data


class LiveStagingCloudflare(StagingCloudflare):
    def __init__(self, account, token):
        super().__init__(account, token)
        self.attempted = False

    def create_version(self, path, payload):
        require(not self.attempted, "LIVE_UPLOAD_ALREADY_ATTEMPTED")
        self.attempted = True
        return super().create_version(path, payload)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--bundle-dir")
    args = parser.parse_args()
    env = os.environ
    def admission():
        return admit(env, STAGE)
    admission()
    if args.gate:
        print("MAXIMUS_LIVE_ADMISSION_PASS", flush=True)
        return
    require(args.bundle_dir, "LIVE_BUNDLE_REQUIRED")
    validate_config(json.loads((ROOT / "wrangler.jsonc").read_text()))
    data = bundle_bytes(args.bundle_dir)
    cf = LiveStagingCloudflare(env.get("CLOUDFLARE_ACCOUNT_ID", ""), env.get("CLOUDFLARE_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_BOT_TOKEN", ""), cf.opener, registered_profile=True)
    result = stage_live_once(cf.read, cf.create_version, telegram, admission, data)
    print("MAXIMUS_LIVE_STAGE_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Fixed reason only; no external exception body, token, namespace, or module.
        print("MAXIMUS_LIVE_STAGE_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "LIVE_STAGE_REVIEW_REQUIRED" else "ADMISSION_OR_READ_FAILED", flush=True)
        raise SystemExit(1) from None
