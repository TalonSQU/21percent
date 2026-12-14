"""Protected U05; exact former enabled UUID, no upload, retry or reactivation."""
import argparse
import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from maximus_deploy import REPO, SHA, require, Refuse, check_context
from maximus_live_entry import owner_run
from maximus_migration_admission import (FAILED_WORKFLOW, exact_tag, job_set,
    success_step, verify_origins, verify_environment, verify_approval)
from maximus_migration_activation_entry import (WORKFLOW as ACTIVATE_WORKFLOW,
    STAGE_WINDOW, TARGET, verify_stage_origin, activation_read_path)
from maximus_stage_recovery import stamp
from maximus_module_migration import source_bridge
from maximus_migration_entry import read_pair
from maximus_migration_rollback import rollback_migration_once
from maximus_live_snapshot import ACCEPTED_VERSION
from maximus_activation_transport import ActivationCloudflare, probe_enabled
from maximus_activate import APPROVED_URL
from maximus_stage_transport import read_telegram_state
from repository_maintenance import api, git

VERSION = "0.2.18"
WORKFLOW = "maximus-migration-rollback.yml"
ENVIRONMENT = "maximus-production"
CONFIRMATION = "ROLLBACK_MAXIMUS_MIGRATION_ONCE"
OWNER_TEST = "NEW_START_HELP_FEED_MINIAPP_PASS"
ACTIVATE_SHA = "cd98ba9cd87bea6d9be0ab0efbee70a85cf94618"
ACTIVATE_RUN = 49315668379
ACTIVATE_WORKFLOW_ID = 453547454
ACTIVATE_JOBS = {"rebuild": 151744919683, "activation": 151745474294}
ACTIVATION_WINDOW = ("2026-12-14T15:34:27Z", "2026-12-14T15:37:11Z")
ACTIVATION_DEPLOYMENT = "d473c1e2-40e9-49c8-a76b-e9fbdc712336"
CONTRACT_SHA = "5e720fc27283dd080376ef5f221c32a3ac80e18e"
ROOT = Path(__file__).resolve().parents[1]


def verify_activation_origin(head, owner, request=api, command=git):
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(ACTIVATE_SHA in chain and CONTRACT_SHA in chain
            and chain.index(CONTRACT_SHA) < chain.index(ACTIVATE_SHA),
            "MIGRATION_ROLLBACK_LINEAGE_REQUIRED")
    for v, sha in (("0.2.16", ACTIVATE_SHA), ("0.2.17", CONTRACT_SHA)):
        require(command("show", sha + ":VERSION") == v, "MIGRATION_ROLLBACK_SOURCE_REQUIRED")
        exact_tag(v, sha, request)
    require(verify_stage_origin(head, owner, request, command) == STAGE_WINDOW,
            "MIGRATION_ROLLBACK_STAGE_REQUIRED")
    path = "actions/runs/" + str(ACTIVATE_RUN)
    run = request(path)
    wf = request("actions/workflows/" + ACTIVATE_WORKFLOW)
    require(owner_run(run, ACTIVATE_SHA, ACTIVATE_WORKFLOW, owner, completed=True)
            and run.get("id") == ACTIVATE_RUN
            and run.get("workflow_id") == wf.get("id") == ACTIVATE_WORKFLOW_ID
            and wf.get("path") == ".github/workflows/" + ACTIVATE_WORKFLOW,
            "MIGRATION_ROLLBACK_ACTIVATION_RUN_REQUIRED")
    history = request("actions/workflows/" + str(ACTIVATE_WORKFLOW_ID) + "/runs", per_page=100)
    rows = history.get("workflow_runs")
    require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and rows[0].get("id") == ACTIVATE_RUN,
            "MIGRATION_ROLLBACK_ACTIVATION_HISTORY_REQUIRED")
    jobs = job_set(request, ACTIVATE_RUN, ACTIVATE_SHA, ACTIVATE_JOBS)
    steps = [success_step(jobs[job], name) for job, name in (
        ("rebuild", "Verify exact owner admission before any cloud credentials"),
        ("rebuild", "Rebuild both exact modules and independently repeat candidate"),
        ("rebuild", "Transfer exact verified bytes only"),
        ("activation", "Download exact run artifact"),
        ("activation", "Verify recorded owner approval before cloud credentials"),
        ("activation", "Activate exact staged architecture once"))]
    times = [stamp(step[key]) for step in steps for key in ("started_at", "completed_at")]
    require(times == sorted(times) and tuple(times[-2:]) == tuple(map(stamp, ACTIVATION_WINDOW))
            and stamp(STAGE_WINDOW[1]) < times[0], "MIGRATION_ROLLBACK_ACTIVATION_TIME_REQUIRED")
    environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
    require(verify_approval(ACTIVATE_RUN, owner, environment_id, request, environment=ENVIRONMENT) is True,
            "MIGRATION_ROLLBACK_ACTIVATION_APPROVAL_REQUIRED")
    return ACTIVATION_WINDOW


def admit(env, *, approved=False, request=api, command=git, ci=check_context,
          bridge=source_bridge, activation_origin=verify_activation_origin, version=None, now=None):
    sha, rid = env.get("EXPECTED_SHA", ""), env.get("GITHUB_RUN_ID", "")
    version = (ROOT / "VERSION").read_text().strip() if version is None else version
    require(version == VERSION and isinstance(sha, str) and SHA.fullmatch(sha)
            and isinstance(rid, str) and re.fullmatch(r"[1-9][0-9]{0,19}", rid)
            and env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_REF") == "refs/heads/main" and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_SHA") == env.get("GITHUB_WORKFLOW_SHA") == sha
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + WORKFLOW + "@refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == env.get("GITHUB_RUN_NUMBER") == "1"
            and env.get("MIGRATION_CONFIRMATION") == CONFIRMATION
            and env.get("OWNER_TEST") == OWNER_TEST
            and command("rev-parse", "HEAD") == sha, "MIGRATION_ROLLBACK_CONTEXT_REQUIRED")
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wid not in (FAILED_WORKFLOW, ACTIVATE_WORKFLOW_ID)
            and wf.get("state") == "active" and wf.get("path") == ".github/workflows/" + WORKFLOW,
            "MIGRATION_ROLLBACK_WORKFLOW_REQUIRED")

    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, WORKFLOW, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "MIGRATION_ROLLBACK_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid, "MIGRATION_ROLLBACK_HISTORY_REQUIRED")
        require(request("branches/main").get("commit", {}).get("sha") == sha,
                "MIGRATION_ROLLBACK_MAIN_MOVED")
        exact_tag(VERSION, sha, request)
        environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
        if approved:
            verify_approval(rid, owner, environment_id, request, environment=ENVIRONMENT)

    boundary()
    now = datetime.now(timezone.utc) if now is None else now
    require(now >= stamp(ACTIVATION_WINDOW[1]) + timedelta(seconds=300),
            "MIGRATION_ROLLBACK_PROPAGATION_WINDOW_REQUIRED")
    require(activation_origin(sha, owner, request, command) == ACTIVATION_WINDOW,
            "MIGRATION_ROLLBACK_ACTIVATION_REQUIRED")
    require(verify_origins(sha, owner, request, command) is True, "MIGRATION_ROLLBACK_ORIGINS_REQUIRED")
    result = bridge(sha)
    require(result.get("status") == "MIGRATION_SOURCE_MATCH" and result.get("target_sha") == sha
            and result.get("deployment_authorized") is False, "MIGRATION_ROLLBACK_BRIDGE_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(value) is int and value > 0 for value in runs),
            "MIGRATION_ROLLBACK_CI_REQUIRED")
    boundary()
    return True



class MigrationRollbackCloudflare(ActivationCloudflare):
    def __init__(self, account, token):
        super().__init__(account, token, ACCEPTED_VERSION)
        self.previous_guard = {"expected_version": TARGET, "expected_deployment": ACTIVATION_DEPLOYMENT}

    def read(self, path):
        return super().read(activation_read_path(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--approved-gate", action="store_true")
    mode.add_argument("--artifact")
    args = parser.parse_args()
    env = os.environ
    approval = lambda: admit(env, approved=True)
    if args.gate or args.approved_gate:
        admit(env, approved=args.approved_gate)
        print("MAXIMUS_MIGRATION_ROLLBACK_GATE_PASS", flush=True)
        return
    approval()
    old, new = read_pair(args.artifact)
    cf = MigrationRollbackCloudflare(env.get("MAXIMUS_ACTIVATE_ACCOUNT_ID", ""),
                                    env.get("MAXIMUS_ACTIVATE_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_ACTIVATE_BOT_TOKEN", ""), cf.opener,
                                   registered_profile=True)
    def probe():
        return probe_enabled(APPROVED_URL, env.get("MAXIMUS_ACTIVATE_WEBHOOK_SECRET", ""))
    result = rollback_migration_once(cf.read, cf.create_deployment, telegram, probe, approval,
        TARGET, old, new, STAGE_WINDOW, ACTIVATION_DEPLOYMENT, ACTIVATION_WINDOW)
    result["verified_main_sha"] = env["EXPECTED_SHA"]
    result["owner_test_attested"] = True
    print("MAXIMUS_MIGRATION_ROLLBACK_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_MIGRATION_ROLLBACK_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "MIGRATION_ROLLBACK_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
