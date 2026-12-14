"""Protected U04; only the reviewed staged UUID, no version upload or retry."""
import argparse
import json
import os
import re
from pathlib import Path
from maximus_deploy import REPO, SHA, require, Refuse, check_context
from maximus_live_entry import owner_run
from maximus_migration_admission import (WORKFLOW as STAGE_WORKFLOW, FAILED_WORKFLOW,
    FAILED_RUN, verify_prewrite_refusal, exact_tag, job_set, success_step, verify_origins,
    verify_environment, verify_approval)
from maximus_stage_recovery import stamp
from maximus_module_migration import source_bridge
from maximus_migration_entry import read_pair
from maximus_migration_activate import activate_migration_once
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT
from maximus_activation_transport import ActivationCloudflare, probe_enabled
from maximus_activate import VERSIONS, DEPLOYMENTS, APPROVED_URL
from maximus_snapshot_entry import read_path
from maximus_stage_transport import read_telegram_state
from maximus_version_safety import version_id
from repository_maintenance import api, git

VERSION = "0.2.16"
WORKFLOW = "maximus-migration-activate.yml"
ENVIRONMENT = "maximus-migration-activate"
CONFIRMATION = "ACTIVATE_MAXIMUS_MIGRATION_ONCE"
STAGE_SHA = "2bcf3e32b9ba1678e36e633c978f8b610c861a78"
STAGE_RUN = 49279832547
STAGE_JOBS = {"rebuild": 151619477618, "stage": 151619866552}
STAGE_WINDOW = ("2026-12-14T12:08:56Z", "2026-12-14T12:10:42Z")
TARGET = "6468cf6c-a3d0-4727-aa57-e5bdb1dcecca"
CONTRACT_SHA = "a4346ad457aeb6baeeec9f19e1612956137377ad"
ROOT = Path(__file__).resolve().parents[1]


def verify_stage_origin(head, owner, request=api, command=git):
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(STAGE_SHA in chain and CONTRACT_SHA in chain
            and chain.index(CONTRACT_SHA) < chain.index(STAGE_SHA),
            "MIGRATION_ACTIVATION_LINEAGE_REQUIRED")
    for v, sha in (("0.2.14", STAGE_SHA), ("0.2.15", CONTRACT_SHA)):
        require(command("show", sha + ":VERSION") == v, "MIGRATION_ACTIVATION_SOURCE_REQUIRED")
        exact_tag(v, sha, request)
    require(verify_prewrite_refusal(owner, request) is True, "MIGRATION_ACTIVATION_STAGE_HISTORY_REQUIRED")
    path = "actions/runs/" + str(STAGE_RUN)
    run = request(path)
    wf = request("actions/workflows/" + STAGE_WORKFLOW)
    require(owner_run(run, STAGE_SHA, STAGE_WORKFLOW, owner, completed=True, first=False)
            and run.get("id") == STAGE_RUN and run.get("run_number") == 2
            and run.get("workflow_id") == wf.get("id") == FAILED_WORKFLOW
            and wf.get("path") == ".github/workflows/" + STAGE_WORKFLOW,
            "MIGRATION_ACTIVATION_STAGE_RUN_REQUIRED")
    history = request("actions/workflows/" + str(FAILED_WORKFLOW) + "/runs", per_page=100)
    rows = history.get("workflow_runs")
    require(history.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and {row.get("id") for row in rows} == {FAILED_RUN, STAGE_RUN},
            "MIGRATION_ACTIVATION_STAGE_HISTORY_REQUIRED")
    jobs = job_set(request, STAGE_RUN, STAGE_SHA, STAGE_JOBS)
    steps = [success_step(jobs[job], name) for job, name in (
        ("rebuild", "Verify exact owner admission before any cloud credentials"),
        ("rebuild", "Rebuild both exact modules and independently repeat candidate"),
        ("rebuild", "Transfer exact verified bytes only"),
        ("stage", "Download exact run artifact"),
        ("stage", "Verify recorded owner approval before cloud credentials"),
        ("stage", "Stage architecture migration once without switching traffic"))]
    times = [stamp(step[key]) for step in steps for key in ("started_at", "completed_at")]
    require(times == sorted(times) and tuple(times[-2:]) == tuple(map(stamp, STAGE_WINDOW)),
            "MIGRATION_ACTIVATION_STAGE_TIME_REQUIRED")
    environment_id = verify_environment(owner, request)
    require(verify_approval(STAGE_RUN, owner, environment_id, request) is True,
            "MIGRATION_ACTIVATION_STAGE_APPROVAL_REQUIRED")
    return STAGE_WINDOW


def admit(env, *, approved=False, request=api, command=git, ci=check_context,
          bridge=source_bridge, stage_origin=verify_stage_origin, version=None):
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
            and command("rev-parse", "HEAD") == sha, "MIGRATION_ACTIVATION_CONTEXT_REQUIRED")
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wid != FAILED_WORKFLOW
            and wf.get("state") == "active" and wf.get("path") == ".github/workflows/" + WORKFLOW,
            "MIGRATION_ACTIVATION_WORKFLOW_REQUIRED")

    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, WORKFLOW, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "MIGRATION_ACTIVATION_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid, "MIGRATION_ACTIVATION_HISTORY_REQUIRED")
        require(request("branches/main").get("commit", {}).get("sha") == sha,
                "MIGRATION_ACTIVATION_MAIN_MOVED")
        exact_tag(VERSION, sha, request)
        environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
        if approved:
            verify_approval(rid, owner, environment_id, request, environment=ENVIRONMENT)

    boundary()
    require(stage_origin(sha, owner, request, command) == STAGE_WINDOW,
            "MIGRATION_ACTIVATION_STAGE_REQUIRED")
    require(verify_origins(sha, owner, request, command) is True, "MIGRATION_ACTIVATION_ORIGINS_REQUIRED")
    result = bridge(sha)
    require(result.get("status") == "MIGRATION_SOURCE_MATCH" and result.get("target_sha") == sha
            and result.get("deployment_authorized") is False, "MIGRATION_ACTIVATION_BRIDGE_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(value) is int and value > 0 for value in runs),
            "MIGRATION_ACTIVATION_CI_REQUIRED")
    boundary()
    return True


def activation_read_path(path):
    if path == VERSIONS + TARGET + "?include=modules":
        return path
    if isinstance(path, str) and path.startswith(DEPLOYMENTS + "/"):
        version_id(path[len(DEPLOYMENTS) + 1:])
        return path
    return read_path(path)


class MigrationActivationCloudflare(ActivationCloudflare):
    def __init__(self, account, token):
        super().__init__(account, token, TARGET)
        self.previous_guard = {"expected_version": ACCEPTED_VERSION, "expected_deployment": ACCEPTED_DEPLOYMENT}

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
        print("MAXIMUS_MIGRATION_ACTIVATION_GATE_PASS", flush=True)
        return
    approval()
    old, new = read_pair(args.artifact)
    cf = MigrationActivationCloudflare(env.get("MAXIMUS_ACTIVATE_ACCOUNT_ID", ""),
                                       env.get("MAXIMUS_ACTIVATE_API_TOKEN", ""))
    def telegram():
        return read_telegram_state(env.get("MAXIMUS_ACTIVATE_BOT_TOKEN", ""), cf.opener,
                                   registered_profile=True)
    def probe():
        return probe_enabled(APPROVED_URL, env.get("MAXIMUS_ACTIVATE_WEBHOOK_SECRET", ""))
    result = activate_migration_once(cf.read, cf.create_deployment, telegram, probe, approval,
                                     TARGET, old, new, STAGE_WINDOW)
    result["verified_main_sha"] = env["EXPECTED_SHA"]
    print("MAXIMUS_MIGRATION_ACTIVATION_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_MIGRATION_ACTIVATION_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "MIGRATION_ACTIVATION_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
