"""Protected U06 restoration; exact retained new UUID, no upload or retry."""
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
from maximus_migration_activation_entry import STAGE_WINDOW, TARGET, activation_read_path
from maximus_migration_rollback_entry import (WORKFLOW as ROLLBACK_WORKFLOW,
    ACTIVATE_WORKFLOW_ID, ACTIVATION_WINDOW, ACTIVATION_DEPLOYMENT, verify_activation_origin)
from maximus_stage_recovery import stamp
from maximus_module_migration import source_bridge
from maximus_migration_entry import read_pair
from maximus_migration_restore import restore_migration_once
from maximus_live_snapshot import ACCEPTED_VERSION
from maximus_activation_transport import ActivationCloudflare, probe_enabled
from maximus_activate import APPROVED_URL
from maximus_stage_transport import read_telegram_state
from repository_maintenance import api, git

VERSION = "0.2.20"
WORKFLOW = "maximus-migration-restore.yml"
ENVIRONMENT = "maximus-production"
CONFIRMATION = "RESTORE_MAXIMUS_MIGRATION_ONCE"
OWNER_TEST = "ROLLED_BACK_START_HELP_FEED_MINIAPP_PASS"
ROLLBACK_SHA = "71a1b7554ca1bb9e69ee1a15e27f44cbbbf224d9"
ROLLBACK_RUN = 49338094046
ROLLBACK_WORKFLOW_ID = 453821189
ROLLBACK_JOBS = {"rebuild": 151825413753, "rollback": 151826079181}
ROLLBACK_WINDOW = ("2026-12-14T16:51:40Z", "2026-12-14T16:55:33Z")
ROLLBACK_DEPLOYMENT = "eaf4b543-4b42-4b97-8ae9-2cc5044b84ef"
CONTRACT_SHA = "eab90da38e96b0737521e19529bd776560b4cd5f"
ROOT = Path(__file__).resolve().parents[1]


def verify_rollback_origin(head, owner, request=api, command=git):
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(ROLLBACK_SHA in chain and CONTRACT_SHA in chain
            and chain.index(CONTRACT_SHA) < chain.index(ROLLBACK_SHA),
            "MIGRATION_RESTORE_LINEAGE_REQUIRED")
    for v, sha in (("0.2.18", ROLLBACK_SHA), ("0.2.19", CONTRACT_SHA)):
        require(command("show", sha + ":VERSION") == v, "MIGRATION_RESTORE_SOURCE_REQUIRED")
        exact_tag(v, sha, request)
    require(verify_activation_origin(head, owner, request, command) == ACTIVATION_WINDOW,
            "MIGRATION_RESTORE_ACTIVATION_REQUIRED")
    path = "actions/runs/" + str(ROLLBACK_RUN)
    run = request(path)
    wf = request("actions/workflows/" + ROLLBACK_WORKFLOW)
    require(owner_run(run, ROLLBACK_SHA, ROLLBACK_WORKFLOW, owner, completed=True)
            and run.get("id") == ROLLBACK_RUN
            and run.get("workflow_id") == wf.get("id") == ROLLBACK_WORKFLOW_ID
            and wf.get("path") == ".github/workflows/" + ROLLBACK_WORKFLOW,
            "MIGRATION_RESTORE_ROLLBACK_RUN_REQUIRED")
    history = request("actions/workflows/" + str(ROLLBACK_WORKFLOW_ID) + "/runs", per_page=100)
    rows = history.get("workflow_runs")
    require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and rows[0].get("id") == ROLLBACK_RUN,
            "MIGRATION_RESTORE_ROLLBACK_HISTORY_REQUIRED")
    jobs = job_set(request, ROLLBACK_RUN, ROLLBACK_SHA, ROLLBACK_JOBS)
    steps = [success_step(jobs[job], name) for job, name in (
        ("rebuild", "Verify exact owner admission before any cloud credentials"),
        ("rebuild", "Rebuild both exact modules and independently repeat candidate"),
        ("rebuild", "Transfer exact verified bytes only"),
        ("rollback", "Download exact run artifact"),
        ("rollback", "Verify recorded owner approval before cloud credentials"),
        ("rollback", "Rollback to exact previous enabled architecture once"))]
    times = [stamp(step[key]) for step in steps for key in ("started_at", "completed_at")]
    require(times == sorted(times) and tuple(times[-2:]) == tuple(map(stamp, ROLLBACK_WINDOW))
            and stamp(ACTIVATION_WINDOW[1]) < times[0], "MIGRATION_RESTORE_ROLLBACK_TIME_REQUIRED")
    environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
    require(verify_approval(ROLLBACK_RUN, owner, environment_id, request, environment=ENVIRONMENT) is True,
            "MIGRATION_RESTORE_ROLLBACK_APPROVAL_REQUIRED")
    return ROLLBACK_WINDOW


def admit(env, *, approved=False, request=api, command=git, ci=check_context,
          bridge=source_bridge, rollback_origin=verify_rollback_origin, version=None, now=None):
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
            and command("rev-parse", "HEAD") == sha, "MIGRATION_RESTORE_CONTEXT_REQUIRED")
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wid not in (FAILED_WORKFLOW, ACTIVATE_WORKFLOW_ID, ROLLBACK_WORKFLOW_ID)
            and wf.get("state") == "active" and wf.get("path") == ".github/workflows/" + WORKFLOW,
            "MIGRATION_RESTORE_WORKFLOW_REQUIRED")

    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, WORKFLOW, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "MIGRATION_RESTORE_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid, "MIGRATION_RESTORE_HISTORY_REQUIRED")
        require(request("branches/main").get("commit", {}).get("sha") == sha,
                "MIGRATION_RESTORE_MAIN_MOVED")
        exact_tag(VERSION, sha, request)
        environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
        if approved:
            verify_approval(rid, owner, environment_id, request, environment=ENVIRONMENT)

    boundary()
    now = datetime.now(timezone.utc) if now is None else now
    require(now >= stamp(ROLLBACK_WINDOW[1]) + timedelta(seconds=300),
            "MIGRATION_RESTORE_PROPAGATION_WINDOW_REQUIRED")
    require(rollback_origin(sha, owner, request, command) == ROLLBACK_WINDOW,
            "MIGRATION_RESTORE_ROLLBACK_REQUIRED")
    require(verify_origins(sha, owner, request, command) is True, "MIGRATION_RESTORE_ORIGINS_REQUIRED")
    result = bridge(sha)
    require(result.get("status") == "MIGRATION_SOURCE_MATCH" and result.get("target_sha") == sha
            and result.get("deployment_authorized") is False, "MIGRATION_RESTORE_BRIDGE_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(value) is int and value > 0 for value in runs),
            "MIGRATION_RESTORE_CI_REQUIRED")
    boundary()
    return True



class MigrationRestoreCloudflare(ActivationCloudflare):
    def __init__(self, account, token):
        super().__init__(account, token, TARGET)
        self.previous_guard = {"expected_version": ACCEPTED_VERSION, "expected_deployment": ROLLBACK_DEPLOYMENT}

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
        print("MAXIMUS_MIGRATION_RESTORE_GATE_PASS", flush=True)
        return
    approval()
    old, new = read_pair(args.artifact)
    cf = MigrationRestoreCloudflare(env.get("MAXIMUS_ACTIVATE_ACCOUNT_ID", ""),
                                    env.get("MAXIMUS_ACTIVATE_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_ACTIVATE_BOT_TOKEN", ""), cf.opener,
                                   registered_profile=True)
    def probe():
        return probe_enabled(APPROVED_URL, env.get("MAXIMUS_ACTIVATE_WEBHOOK_SECRET", ""))
    result = restore_migration_once(cf.read, cf.create_deployment, telegram, probe, approval,
        TARGET, old, new, STAGE_WINDOW, ACTIVATION_DEPLOYMENT, ACTIVATION_WINDOW,
        ROLLBACK_DEPLOYMENT, ROLLBACK_WINDOW)
    result["verified_main_sha"] = env["EXPECTED_SHA"]
    result["rollback_owner_test_attested"] = True
    print("MAXIMUS_MIGRATION_RESTORE_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_MIGRATION_RESTORE_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "MIGRATION_RESTORE_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
