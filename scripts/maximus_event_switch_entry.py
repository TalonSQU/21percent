"""Protected first content activation/rollback; no upload, automatic retry or rollback."""
import argparse
import json
import os
import re

from maximus_activate import APPROVED_URL, DEPLOYMENTS, VERSIONS
from maximus_activation_transport import ActivationCloudflare, probe_enabled
from maximus_deploy import Refuse, require
from maximus_event_admission import PROFILES, admission
from maximus_event_artifact import read_pair
from maximus_event_stage import BASE_IDS, RESTORED_VERSION, RESTORATION_DEPLOYMENT, RESTORATION_WINDOW
from maximus_event_switch import activate_event_once, rollback_event_once, verified_pair, interval
from maximus_event_transport import READS, INVENTORY_PATH
from maximus_live_entry import owner_run
from maximus_migration_admission import job_set, success_step, verify_environment, verify_approval
from maximus_stage_transport import read_telegram_state
from maximus_version_safety import version_id
from repository_maintenance import api

STEPS = {
    "stage": ("stage", "Stage exact content version once without switching traffic"),
    "activate": ("activation", "Activate exact staged content once"),
}


def positive_run(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value),
            "EVENT_SWITCH_RUN_REQUIRED")
    return int(value)


def successful_origin(sha, run_id, mode, owner, request=api):
    require(mode in STEPS and type(run_id) is int and run_id > 0,
            "EVENT_SWITCH_ORIGIN_REQUIRED")
    workflow, environment, _ = PROFILES[mode]
    job_name, step_name = STEPS[mode]
    wf = request("actions/workflows/" + workflow)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("state") == "active"
            and wf.get("path") == ".github/workflows/" + workflow,
            "EVENT_SWITCH_ORIGIN_WORKFLOW_REQUIRED")
    path = "actions/runs/" + str(run_id)
    run = request(path)
    require(owner_run(run, sha, workflow, owner, completed=True)
            and run.get("id") == run_id and run.get("workflow_id") == wid,
            "EVENT_SWITCH_ORIGIN_RUN_REQUIRED")
    history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
    require(history.get("total_count") == 1
            and isinstance(history.get("workflow_runs"), list)
            and len(history["workflow_runs"]) == 1
            and history["workflow_runs"][0].get("id") == run_id,
            "EVENT_SWITCH_ORIGIN_HISTORY_REQUIRED")
    listing = request(path + "/attempts/1/jobs", per_page=100)
    rows = listing.get("jobs")
    require(isinstance(rows, list) and listing.get("total_count") == len(rows) == 2
            and all(isinstance(row, dict) and type(row.get("id")) is int
                    and row["id"] > 0 for row in rows)
            and {row.get("name") for row in rows} == {"rebuild", job_name}
            and len({row["id"] for row in rows}) == 2,
            "EVENT_SWITCH_ORIGIN_JOBS_REQUIRED")
    jobs = job_set(request, run_id, sha, {row["name"]: row["id"] for row in rows})
    steps = [success_step(jobs["rebuild"], name) for name in (
        "Verify exact event admission before any cloud credentials",
        "Rebuild restored and current modules and independently repeat current",
        "Transfer exact event module pair")]
    steps += [success_step(jobs[job_name], name) for name in (
        "Download exact run artifact",
        "Verify recorded owner approval before cloud credentials", step_name)]
    windows = [(row.get("started_at"), row.get("completed_at")) for row in steps]
    times = [value for window in windows for value in interval(window)]
    require(times == sorted(times), "EVENT_SWITCH_ORIGIN_TIME_REQUIRED")
    environment_id = verify_environment(owner, request, environment=environment)
    require(verify_approval(run_id, owner, environment_id, request,
                            environment=environment) is True,
            "EVENT_SWITCH_ORIGIN_APPROVAL_REQUIRED")
    return windows[-1]


def switch_admission(env, mode, *, approved=False, request=api, gate=admission,
                     origin=successful_origin):
    require(mode in ("activate", "rollback"), "EVENT_SWITCH_MODE_REQUIRED")
    sha = env.get("EXPECTED_SHA", "")
    target = version_id(env.get("TARGET_VERSION", ""))
    require(target not in BASE_IDS, "EVENT_SWITCH_TARGET_REQUIRED")
    stage_run = positive_run(env.get("STAGE_RUN_ID", ""))
    activation_run, activation_id = None, None
    if mode == "rollback":
        activation_run = positive_run(env.get("ACTIVATION_RUN_ID", ""))
        activation_id = version_id(env.get("ACTIVATION_DEPLOYMENT_ID", ""))
        require(activation_run != stage_run and activation_id != RESTORATION_DEPLOYMENT,
                "EVENT_ROLLBACK_ORIGIN_REQUIRED")
    boundary = gate(env, approved=approved, request=request, mode=mode)
    owner = request("").get("owner") or {}

    def origins():
        stage = origin(sha, stage_run, "stage", owner, request)
        require(interval(RESTORATION_WINDOW)[1] < interval(stage)[0],
                "EVENT_SWITCH_ORIGIN_TIME_REQUIRED")
        active = None
        if mode == "rollback":
            active = origin(sha, activation_run, "activate", owner, request)
            require(interval(stage)[1] <= interval(active)[0],
                    "EVENT_ROLLBACK_ORIGIN_REQUIRED")
        return stage, active

    windows = origins()
    require(boundary() is True, "EVENT_SWITCH_ADMISSION_REQUIRED")

    def before_write():
        require(origins() == windows and boundary() is True, "EVENT_SWITCH_ORIGIN_CHANGED")
        return True

    return boundary, before_write, target, windows[0], activation_id, windows[1]


class EventSwitchCloudflare(ActivationCloudflare):
    """Reuse bounded no-retry POST with a fixed previous deployment guard."""
    def __init__(self, account, token, candidate, previous_version, previous_id, target):
        super().__init__(account, token, target)
        self.candidate = version_id(candidate)
        self.previous_guard = {"expected_version": version_id(previous_version),
                               "expected_deployment": version_id(previous_id)}
        require(self.candidate not in BASE_IDS and
                (self.target, previous_version) in ((self.candidate, RESTORED_VERSION),
                                                    (RESTORED_VERSION, self.candidate)),
                "EVENT_SWITCH_TRANSPORT_TARGET_REQUIRED")

    def read(self, path):
        allowed = isinstance(path, str) and (
            path in READS or path == VERSIONS + self.candidate + "?include=modules"
            or INVENTORY_PATH.fullmatch(path) is not None)
        if isinstance(path, str) and path.startswith(DEPLOYMENTS + "/"):
            version_id(path.removeprefix(DEPLOYMENTS + "/"))
            allowed = True
        require(allowed, "EVENT_SWITCH_TRANSPORT_READ_REFUSED")
        return super().read(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("activate", "rollback"), required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--gate", action="store_true")
    choice.add_argument("--approved-gate", action="store_true")
    choice.add_argument("--artifact")
    args = parser.parse_args()
    boundary, before_write, target, stage, activation_id, activation = switch_admission(
        os.environ, args.mode, approved=not args.gate)
    if args.gate or args.approved_gate:
        print("MAXIMUS_EVENT_SWITCH_ADMISSION_PASS", flush=True)
        return
    old, new = read_pair(args.artifact)
    rollback = args.mode == "rollback"
    previous_version = target if rollback else RESTORED_VERSION
    previous_id = activation_id if rollback else RESTORATION_DEPLOYMENT
    previous_window = activation if rollback else RESTORATION_WINDOW
    cf = EventSwitchCloudflare(os.environ.get("MAXIMUS_ACTIVATE_ACCOUNT_ID", ""),
        os.environ.get("MAXIMUS_ACTIVATE_API_TOKEN", ""), target, previous_version,
        previous_id, RESTORED_VERSION if rollback else target)
    telegram = lambda: read_telegram_state(os.environ.get("MAXIMUS_ACTIVATE_BOT_TOKEN", ""),
                                           cf.opener, registered_profile=True)
    probe = lambda: probe_enabled(APPROVED_URL, os.environ.get("MAXIMUS_ACTIVATE_WEBHOOK_SECRET", ""))
    snapshot, _ = verified_pair(cf.read, telegram, boundary, target, old, new, stage)

    def create(path, payload):
        require(before_write() is True, "EVENT_SWITCH_ADMISSION_REQUIRED")
        snapshot(previous_id, previous_version, previous_window)
        return cf.create_deployment(path, payload)

    arguments = (cf.read, create, telegram, probe, boundary, target, old, new, stage)
    result = (rollback_event_once(*arguments, activation_id, activation)
              if rollback else activate_event_once(*arguments))
    result["verified_main_sha"] = os.environ["EXPECTED_SHA"]
    print("MAXIMUS_EVENT_SWITCH_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_EVENT_SWITCH_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "EVENT_SWITCH_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
