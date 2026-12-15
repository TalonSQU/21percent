"""Protected U06 final acceptance. No provider mutation interface or deployment credential."""
import argparse
import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from maximus_deploy import REPO, SHA, require, check_context, Cloudflare
from maximus_live_entry import owner_run
from maximus_migration_admission import (FAILED_WORKFLOW, exact_tag, job_set,
    success_step, verify_origins, verify_environment, verify_approval)
from maximus_migration_activation_entry import STAGE_WINDOW, TARGET, activation_read_path
from maximus_migration_rollback_entry import (ACTIVATE_WORKFLOW_ID, ACTIVATION_WINDOW,
    ACTIVATION_DEPLOYMENT)
from maximus_migration_restore_entry import (WORKFLOW as RESTORE_WORKFLOW,
    ENVIRONMENT as PRODUCTION_ENVIRONMENT, ROLLBACK_WORKFLOW_ID, ROLLBACK_WINDOW,
    ROLLBACK_DEPLOYMENT, verify_rollback_origin)
from maximus_stage_recovery import stamp
from maximus_module_migration import source_bridge
from maximus_migration_entry import read_pair
from maximus_migration_acceptance import accept_migration, OWNER_TEST, NETWORK
from maximus_activation_transport import probe_enabled
from maximus_activate import APPROVED_URL, DEPLOYMENTS
from maximus_stage_transport import read_telegram_state
from repository_maintenance import api, git

VERSION = "0.2.22"
WORKFLOW = "maximus-migration-acceptance.yml"
ENVIRONMENT = "maximus-readonly"
CONFIRMATION = "READ_MAXIMUS_MIGRATION_ACCEPTANCE"
RESTORE_SHA = "e3eac4f0eb2cf220debabd91b1e626365ac74f43"
ACCEPTANCE_SHA = "0776db79d76dd9b0ace199c9d015cfdec7e06f09"
RESTORE_RUN = 49351424919
RESTORE_WORKFLOW_ID = 453923074
RESTORE_JOBS = {"rebuild": 151873510642, "restore": 151874208859}
RESTORATION_WINDOW = ("2026-12-14T19:37:30Z", "2026-12-14T19:40:30Z")
RESTORATION_DEPLOYMENT = "bbe73f86-1c06-4238-9ba3-cf6598804ab2"
ROOT = Path(__file__).resolve().parents[1]


def verify_restoration_origin(head, owner, request=api, command=git):
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(RESTORE_SHA in chain and ACCEPTANCE_SHA in chain
            and chain.index(ACCEPTANCE_SHA) < chain.index(RESTORE_SHA),
            "MIGRATION_ACCEPTANCE_LINEAGE_REQUIRED")
    for v, sha in (("0.2.20", RESTORE_SHA), ("0.2.21", ACCEPTANCE_SHA)):
        require(command("show", sha + ":VERSION") == v, "MIGRATION_ACCEPTANCE_SOURCE_REQUIRED")
        exact_tag(v, sha, request)
    require(verify_rollback_origin(head, owner, request, command) == ROLLBACK_WINDOW,
            "MIGRATION_ACCEPTANCE_ROLLBACK_REQUIRED")
    path = "actions/runs/" + str(RESTORE_RUN)
    run = request(path)
    wf = request("actions/workflows/" + RESTORE_WORKFLOW)
    require(owner_run(run, RESTORE_SHA, RESTORE_WORKFLOW, owner, completed=True)
            and run.get("id") == RESTORE_RUN
            and run.get("workflow_id") == wf.get("id") == RESTORE_WORKFLOW_ID
            and wf.get("path") == ".github/workflows/" + RESTORE_WORKFLOW,
            "MIGRATION_ACCEPTANCE_RESTORE_RUN_REQUIRED")
    history = request("actions/workflows/" + str(RESTORE_WORKFLOW_ID) + "/runs", per_page=100)
    rows = history.get("workflow_runs")
    require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and rows[0].get("id") == RESTORE_RUN,
            "MIGRATION_ACCEPTANCE_RESTORATION_HISTORY_REQUIRED")
    jobs = job_set(request, RESTORE_RUN, RESTORE_SHA, RESTORE_JOBS)
    steps = [success_step(jobs[job], name) for job, name in (
        ("rebuild", "Verify exact owner admission before any cloud credentials"),
        ("rebuild", "Rebuild both exact modules and independently repeat candidate"),
        ("rebuild", "Transfer exact verified bytes only"),
        ("restore", "Download exact run artifact"),
        ("restore", "Verify recorded owner approval before cloud credentials"),
        ("restore", "Restore exact staged architecture once after verified rollback"))]
    times = [stamp(step[key]) for step in steps for key in ("started_at", "completed_at")]
    require(times == sorted(times) and tuple(times[-2:]) == tuple(map(stamp, RESTORATION_WINDOW))
            and stamp(ROLLBACK_WINDOW[1]) < times[0], "MIGRATION_ACCEPTANCE_RESTORATION_TIME_REQUIRED")
    environment_id = verify_environment(owner, request, environment=PRODUCTION_ENVIRONMENT)
    require(verify_approval(RESTORE_RUN, owner, environment_id, request, environment=PRODUCTION_ENVIRONMENT) is True,
            "MIGRATION_ACCEPTANCE_RESTORATION_APPROVAL_REQUIRED")
    return RESTORATION_WINDOW


def admit(env, *, approved=False, request=api, command=git, ci=check_context,
          bridge=source_bridge, restoration_origin=verify_restoration_origin, version=None, now=None):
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
            and env.get("NETWORK_ATTESTATION") in NETWORK
            and command("rev-parse", "HEAD") == sha, "MIGRATION_ACCEPTANCE_CONTEXT_REQUIRED")
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wid not in (FAILED_WORKFLOW, ACTIVATE_WORKFLOW_ID, ROLLBACK_WORKFLOW_ID, RESTORE_WORKFLOW_ID)
            and wf.get("state") == "active" and wf.get("path") == ".github/workflows/" + WORKFLOW,
            "MIGRATION_ACCEPTANCE_WORKFLOW_REQUIRED")

    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, WORKFLOW, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "MIGRATION_ACCEPTANCE_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid, "MIGRATION_ACCEPTANCE_HISTORY_REQUIRED")
        require(request("branches/main").get("commit", {}).get("sha") == sha,
                "MIGRATION_ACCEPTANCE_MAIN_MOVED")
        exact_tag(VERSION, sha, request)
        environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
        if approved:
            verify_approval(rid, owner, environment_id, request, environment=ENVIRONMENT)

    boundary()
    now = datetime.now(timezone.utc) if now is None else now
    require(isinstance(now, datetime) and now.utcoffset() is not None
            and now >= stamp(RESTORATION_WINDOW[1]) + timedelta(seconds=300),
            "MIGRATION_ACCEPTANCE_PROPAGATION_WINDOW_REQUIRED")
    require(restoration_origin(sha, owner, request, command) == RESTORATION_WINDOW,
            "MIGRATION_ACCEPTANCE_RESTORATION_REQUIRED")
    require(verify_origins(sha, owner, request, command) is True, "MIGRATION_ACCEPTANCE_ORIGINS_REQUIRED")
    result = bridge(sha)
    require(result.get("status") == "MIGRATION_SOURCE_MATCH" and result.get("target_sha") == sha
            and result.get("deployment_authorized") is False, "MIGRATION_ACCEPTANCE_BRIDGE_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(value) is int and value > 0 for value in runs),
            "MIGRATION_ACCEPTANCE_CI_REQUIRED")
    boundary()
    return True




def acceptance_read_path(path):
    if isinstance(path, str) and path.startswith(DEPLOYMENTS + "/"):
        require(path == DEPLOYMENTS + "/" + RESTORATION_DEPLOYMENT,
                "MIGRATION_ACCEPTANCE_READ_PATH_REFUSED")
    return activation_read_path(path)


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
        print("MAXIMUS_MIGRATION_ACCEPTANCE_GATE_PASS", flush=True)
        return
    approval()
    old, new = read_pair(args.artifact)
    cf = Cloudflare(env.get("MAXIMUS_READONLY_ACCOUNT_ID", ""),
                    env.get("MAXIMUS_READONLY_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_READONLY_BOT_TOKEN", ""), cf.opener,
                                   registered_profile=True)
    def probe():
        return probe_enabled(APPROVED_URL, env.get("MAXIMUS_READONLY_WEBHOOK_SECRET", ""))
    result = accept_migration(lambda path: cf.read(acceptance_read_path(path)),
        telegram, probe, approval, TARGET, old, new, STAGE_WINDOW,
        ACTIVATION_DEPLOYMENT, ACTIVATION_WINDOW, ROLLBACK_DEPLOYMENT, ROLLBACK_WINDOW,
        RESTORATION_DEPLOYMENT, RESTORATION_WINDOW, owner_test=env["OWNER_TEST"],
        network=env["NETWORK_ATTESTATION"])
    result["verified_main_sha"] = env["EXPECTED_SHA"]
    print("MAXIMUS_MIGRATION_ACCEPTANCE_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("MAXIMUS_MIGRATION_ACCEPTANCE_REFUSED", flush=True)
        raise SystemExit(1) from None
