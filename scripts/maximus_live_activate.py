"""First enabled-to-enabled activation. Exact successful staging provenance.
No Telegram writes, force, queue reset, or retries. Never execute PR code.
"""
import argparse
import json
import os
import re
from maximus_deploy import Cloudflare, WORKER, require, Refuse, preflight
from maximus_live_entry import (admit, owner_run, bundle_bytes, STAGE, ACTIVATE)
from maximus_live_stage import (PREVIOUS, PREVIOUS_DEPLOYMENT, PREVIOUS_WINDOW,
    CANDIDATE_DIGEST, exact_inventory, require_registered, verify_live_version)
from maximus_activate import VERSIONS, DEPLOYMENTS, APPROVED_URL, deployment_ack
from maximus_activation_transport import ActivationCloudflare, probe_enabled
from maximus_cutover_provenance import verify_trial_deployment
from maximus_deployment_confirmation import latest_row, identity, exact_traffic
from maximus_stage import INITIAL_DIGEST, verify_staged, bindings_by_name
from maximus_stage_recovery import stamp
from maximus_stage_transport import read_telegram_state
from maximus_version_safety import INITIAL_VERSION, version_id
from repository_maintenance import api

STAGE_STEP = "Stage exact enabled update without traffic change"
ACTIVATE_STEP = "Activate exact staged enabled update"


def successful_step(sha, run_id, workflow, job_name, step_name, request=api):
    require(type(run_id) is int and run_id > 0, "LIVE_RUN_ID_REQUIRED")
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + workflow)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("path") == ".github/workflows/" + workflow,
            "LIVE_WORKFLOW_NOT_VERIFIED")
    run = request("actions/runs/" + str(run_id))
    require(owner_run(run, sha, workflow, owner, completed=True)
            and run.get("id") == run_id and run.get("workflow_id") == wid, "LIVE_ORIGIN_NOT_VERIFIED")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/1/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1,
            "LIVE_ORIGIN_JOBS_NOT_VERIFIED")
    job = rows[0]
    require(job.get("name") == job_name and job.get("run_id") == run_id
            and job.get("run_attempt") == 1 and job.get("head_sha") == sha
            and job.get("status") == "completed" and job.get("conclusion") == "success",
            "LIVE_ORIGIN_JOB_NOT_VERIFIED")
    steps = [s for s in job.get("steps", []) if s.get("name") == step_name]
    require(len(steps) == 1 and steps[0].get("status") == "completed"
            and steps[0].get("conclusion") == "success", "LIVE_ORIGIN_STEP_NOT_VERIFIED")
    start, end = stamp(steps[0].get("started_at")), stamp(steps[0].get("completed_at"))
    require(start <= end, "LIVE_ORIGIN_TIME_INVALID")
    return start, end


def staged_pair(read, target, data, window):
    require(target not in {INITIAL_VERSION, PREVIOUS}, "LIVE_VERSION_NOT_NEW")
    exact_inventory(read, {INITIAL_VERSION, PREVIOUS, target})
    initial = read(VERSIONS + INITIAL_VERSION + "?include=modules").get("result")
    previous = read(VERSIONS + PREVIOUS + "?include=modules").get("result")
    candidate = read(VERSIONS + target + "?include=modules").get("result")
    verify_staged(initial, previous, PREVIOUS, digest=INITIAL_DIGEST)
    verify_live_version(previous, candidate, target, data)
    rows = read(VERSIONS.rstrip("/") + "?page=1&per_page=20").get("result")
    matches = [row for row in rows if row.get("id") == target]
    require(len(matches) == 1 and window[0] <= stamp(candidate.get("created_on")) <= window[1]
            and stamp(matches[0].get("created_on")) == stamp(candidate.get("created_on")),
            "LIVE_STAGE_CREATION_NOT_VERIFIED")
    exact_inventory(read, {INITIAL_VERSION, PREVIOUS, target})
    return bindings_by_name(candidate, True)


def verify_route(read, namespace):
    exists, url = preflight(read)
    require(exists and url + "/telegram" == APPROVED_URL, "LIVE_ROUTE_CHANGED")
    settings = read("scripts/" + WORKER + "/settings").get("result")
    require(bindings_by_name(settings, True) == namespace, "LIVE_NAMESPACE_CHANGED")
    route = read("scripts/" + WORKER + "/subdomain").get("result")
    require(route.get("enabled") is True and route.get("previews_enabled") is False,
            "LIVE_ROUTE_CHANGED")


def verify_probe(probe):
    result = probe()
    require(result.get("unauthorized") == 403 and result.get("authenticated_invalid") == 400
            and result.get("exact_body_no_store") is True, "LIVE_PROBE_FAILED")


def activate_live_once(read, create, telegram, probe, admission, target, data, window):
    target = version_id(target)
    def before():
        require(admission() is True, "LIVE_ADMISSION_REFUSED")
        namespace = staged_pair(read, target, data, window)
        verify_route(read, namespace)
        require_registered(telegram())
        verify_trial_deployment(read, PREVIOUS, PREVIOUS_DEPLOYMENT, window=PREVIOUS_WINDOW)
        return namespace
    before()
    verify_probe(probe)
    namespace = before()
    try:
        response = create(DEPLOYMENTS, {"strategy": "percentage",
                          "versions": [{"version_id": target, "percentage": 100}]})
        deployment = deployment_ack(response, target)
        def after():
            require(admission() is True, "LIVE_ADMISSION_REFUSED")
            require(staged_pair(read, target, data, window) == namespace, "LIVE_NAMESPACE_CHANGED")
            verify_route(read, namespace)
            require_registered(telegram())
            row = latest_row(read)
            ident, created = identity(row)
            exact_traffic(row, target)
            require(ident == deployment and created > stamp(PREVIOUS_WINDOW[0]),
                    "LIVE_DEPLOYMENT_CHANGED")
            verify_trial_deployment(read, target, deployment, window=(created.isoformat(), created.isoformat()))
        after()
        verify_probe(probe)
        after()
        return {"status": "LIVE_UPDATE_ACTIVE_VERIFIED", "version": target,
                "deployment_id": deployment, "previous_version": PREVIOUS,
                "module_sha256": CANDIDATE_DIGEST, "webhook_unchanged": True,
                "namespace_verified": True, "real_delivery_verified": False}
    except Exception:
        raise Refuse("LIVE_ACTIVATION_REVIEW_REQUIRED") from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    args = parser.parse_args()
    env = os.environ
    sha = env.get("EXPECTED_SHA", "")
    target = version_id(env.get("TARGET_VERSION", ""))
    run = env.get("STAGE_RUN_ID", "")
    require(re.fullmatch(r"[1-9][0-9]{0,19}", run), "LIVE_RUN_ID_REQUIRED")
    def admission():
        return admit(env, ACTIVATE)
    admission()
    window = successful_step(sha, int(run), STAGE, "stage", STAGE_STEP)
    data = bundle_bytes(args.bundle_dir)
    cf = ActivationCloudflare(env.get("CLOUDFLARE_ACCOUNT_ID", ""),
                              env.get("CLOUDFLARE_API_TOKEN", ""), target)
    cf.previous_guard = {"expected_version": PREVIOUS, "expected_deployment": PREVIOUS_DEPLOYMENT}
    telegram = lambda: read_telegram_state(env.get("MAXIMUS_BOT_TOKEN", ""), cf.opener, registered_profile=True)
    probe = lambda: probe_enabled(APPROVED_URL, env.get("TELEGRAM_WEBHOOK_SECRET", ""))
    result = activate_live_once(cf.read, cf.create_deployment, telegram, probe, admission, target, data, window)
    print("MAXIMUS_LIVE_ACTIVATION_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_LIVE_ACTIVATION_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "LIVE_ACTIVATION_REVIEW_REQUIRED" else "ADMISSION_OR_READ_FAILED", flush=True)
        raise SystemExit(1) from None
