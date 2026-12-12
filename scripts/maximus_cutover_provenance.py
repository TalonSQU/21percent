"""Registration requires an exact, reviewed activation/rollback/reactivation trial.

The record is pinned from reviewed protected job logs, not operator input.
The failed first write is never reclassified as successful: require its exact
origin and read-only recovery, failed rollback and read-only recovery,
then a successful reactivation on the corrected source.
No Telegram or Cloudflare writes. No record means fail closed.
"""
from maximus_deploy import require, Refuse, exact_pass, WORKFLOWS
from maximus_activate import DEPLOYMENTS
from maximus_deployment_confirmation import latest_row, identity, exact_traffic
from maximus_rollback_recovery import verify_failed_rollback, ROLLBACK_RUN, ROLLBACK_JOB
from maximus_activation_recovery import ORIGIN_RUN, ORIGIN_JOB, verify_failed_activation
from maximus_stage import INITIAL_DIGEST
from maximus_stage_recovery import stamp
from maximus_version_safety import INITIAL_VERSION, version_id
from maximus_recovered_provenance import RECOVERY_RECORD, verify_activation_provenance
from maximus_staging_provenance import positive_id
from repository_maintenance import REPO, SHA, api, git

TRIAL_SHA = "9d6cbadfa9aeb5f2b4db7488ab2fe7f83af029ee"
TRIAL_VERSION = "0.1.97"
ACTIVATION_RECOVERY_WORKFLOW = 451356238
ACTIVATION_RECOVERY_PATH = ".github/workflows/maximus-activation-recovery.yml"
ACTIVATION_RECOVERY_STEP = "Recover active deployment without Cloudflare or Telegram writes"
TRIAL_WORKFLOW = 451021560
TRIAL_PATH = ".github/workflows/maximus-cloud-activation.yml"
# Reviewed protected recovery log: 2026-12-12 18:01:50 UTC.
# First write remains FAILED; successful readback is not a write acknowledgement.
FIRST_ACTIVATION_RECOVERY = {
    "run_id": 49007311037, "attempt": 1, "job_id": 150737877477,
    "deployment_id": "a8519a3d-25fa-4bb3-a76b-0cce62c8bc7b",
    "version_id": RECOVERY_RECORD["target_id"],
    "created_on": "2026-12-12T17:26:04.223019+00:00",
    "failed_run": ORIGIN_RUN, "failed_job": ORIGIN_JOB,
    "status": "ACTIVE_READBACK_VERIFIED",
    "webhook_registered": False, "write_acknowledgement_verified": False,
}
REACTIVATION_SOURCE_SHA = "7f3f4cdd4de57247e7a851f974fc86f5e3d296f2"
REACTIVATION_SOURCE_VERSION = "0.1.98"
ROLLBACK_RECOVERY_WORKFLOW = 451391852
ROLLBACK_RECOVERY_PATH = ".github/workflows/maximus-rollback-recovery.yml"
ROLLBACK_RECOVERY_STEP = "Recover disabled deployment without Cloudflare or Telegram writes"
# Reviewed exact recovery log 2026-12-12T19:00:12.2789257Z, attempt 1.
ROLLBACK_RECOVERY_RECORD = {
    "run_id": 49013313134, "attempt": 1, "job_id": 150757586383,
    "deployment_id": "8e100475-4e83-4a79-b69c-f9c587b8157d",
    "version_id": INITIAL_VERSION,
    "staged_version": RECOVERY_RECORD["target_id"],
    "module_sha256": INITIAL_DIGEST,
    "created_on": "2026-12-12T18:09:12.243616+00:00",
    "previous_deployment_id": FIRST_ACTIVATION_RECOVERY["deployment_id"],
    "failed_run": ROLLBACK_RUN, "failed_job": ROLLBACK_JOB,
    "status": "DISABLED_READBACK_VERIFIED",
    "enabled": False, "webhook_registered": False,
    "write_acknowledgement_verified": False, "disabled_probes_verified": True,
}
# Reviewed protected activation result 2026-12-12T19:07:52.8279469Z.
# Canonical POST-ID confirmation succeeded; original failed runs stay FAILED.
REACTIVATION_RECORD = {
    "run_id": 49014104702, "attempt": 1, "job_id": 150760116193,
    "deployment_id": "caa18ae1-18ae-4336-b46a-79b1aba2297d",
    "version_id": RECOVERY_RECORD["target_id"],
}
TRIAL_RECORD = {
    "source_sha": REACTIVATION_SOURCE_SHA,
    "target_id": RECOVERY_RECORD["target_id"],
    "digest": INITIAL_DIGEST,
    "recovery": FIRST_ACTIVATION_RECOVERY,
    "rollback_recovery": ROLLBACK_RECOVERY_RECORD,
    "reactivation": REACTIVATION_RECORD,
}

OPERATIONS = ("activate",)
STEP_NAMES = {
    "activate": "Activate exact staged version once",
    "rollback-before-webhook": "Roll back to initial disabled version before webhook",
}
ALL_STEPS = (
    "Read-only Telegram readiness before activation",
    "Inspect staged version without Telegram credentials",
    STEP_NAMES["activate"],
    "Verify active version without bot token",
    STEP_NAMES["rollback-before-webhook"],
)


def verify_trial_run(record, operation, expected_version, request, *, source_sha=REACTIVATION_SOURCE_SHA):
    require(isinstance(record, dict) and set(record) == {
        "run_id", "attempt", "job_id", "deployment_id", "version_id"},
        "TRIAL_RUN_RECORD_REQUIRED")
    run_id, attempt, job_id = (record[k] for k in ("run_id", "attempt", "job_id"))
    require(all(positive_id(v) for v in (run_id, attempt, job_id))
            and attempt == 1 and operation == "activate" and record["version_id"] == expected_version, "TRIAL_RECORD_MISMATCH")
    deployment_id = version_id(record["deployment_id"])
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and run.get("run_attempt") == attempt and run.get("workflow_id") == TRIAL_WORKFLOW
            and run.get("path") == TRIAL_PATH and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == source_sha
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "TRIAL_RUN_NOT_VERIFIED")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/" + str(attempt) + "/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and all(isinstance(j, dict) and j.get("run_id") == run_id
                    and j.get("run_attempt") == attempt and j.get("head_sha") == source_sha
                    and j.get("status") == "completed" and j.get("conclusion") == "success"
                    for j in rows)
            and {j.get("name") for j in rows} == {"gate", "activation"}, "TRIAL_JOBS_NOT_VERIFIED")
    job = next(j for j in rows if j["name"] == "activation")
    require(job.get("id") == job_id, "TRIAL_JOB_ID_MISMATCH")
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            and len({s.get("name") for s in steps}) == len(steps), "TRIAL_STEPS_NOT_VERIFIED")
    by_name = {s["name"]: s for s in steps}
    for name in ALL_STEPS:
        success = (name == STEP_NAMES[operation] or
                   (operation == "activate" and name == ALL_STEPS[0]))
        step = by_name.get(name, {})
        require(step.get("status") == "completed"
                and step.get("conclusion") == ("success" if success else "skipped"),
                "TRIAL_OPERATION_NOT_VERIFIED")
    step = by_name[STEP_NAMES[operation]]
    started, completed = stamp(step.get("started_at")), stamp(step.get("completed_at"))
    require(started <= completed, "TRIAL_STEP_TIME_INVALID")
    return started, completed, deployment_id


def verify_recovered_first_activation(record, target, failed_window, request):
    require(isinstance(record, dict) and set(record) == {
        "run_id", "attempt", "job_id", "deployment_id", "version_id",
        "created_on", "failed_run", "failed_job", "status",
        "webhook_registered", "write_acknowledgement_verified"},
        "ACTIVATION_RECOVERY_RECORD_REQUIRED")
    run_id, attempt, job_id = (record[k] for k in ("run_id", "attempt", "job_id"))
    require(all(positive_id(v) for v in (run_id, attempt, job_id))
            and record["version_id"] == target
            and record["failed_run"] == ORIGIN_RUN and record["failed_job"] == ORIGIN_JOB
            and record["status"] == "ACTIVE_READBACK_VERIFIED"
            and record["webhook_registered"] is False
            and record["write_acknowledgement_verified"] is False,
            "ACTIVATION_RECOVERY_RECORD_MISMATCH")
    deployment_id = version_id(record["deployment_id"])
    created = stamp(record["created_on"])
    require(failed_window[0] <= created <= failed_window[1], "ACTIVATION_RECOVERY_CREATION_MISMATCH")
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and run.get("run_attempt") == attempt
            and run.get("workflow_id") == ACTIVATION_RECOVERY_WORKFLOW
            and run.get("path") == ACTIVATION_RECOVERY_PATH
            and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == TRIAL_SHA
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "ACTIVATION_RECOVERY_RUN_NOT_VERIFIED")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/" + str(attempt) + "/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and all(isinstance(j, dict) and j.get("run_id") == run_id
                    and j.get("run_attempt") == attempt and j.get("head_sha") == TRIAL_SHA
                    and j.get("status") == "completed" and j.get("conclusion") == "success"
                    for j in rows)
            and {j.get("name") for j in rows} == {"gate", "recovery"},
            "ACTIVATION_RECOVERY_JOBS_NOT_VERIFIED")
    job = next(j for j in rows if j["name"] == "recovery")
    require(job.get("id") == job_id, "ACTIVATION_RECOVERY_JOB_MISMATCH")
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            and len({s.get("name") for s in steps}) == len(steps),
            "ACTIVATION_RECOVERY_STEPS_NOT_VERIFIED")
    step = next((s for s in steps if s.get("name") == ACTIVATION_RECOVERY_STEP), {})
    require(step.get("status") == "completed" and step.get("conclusion") == "success",
            "ACTIVATION_RECOVERY_STEP_NOT_VERIFIED")
    started, completed = stamp(step.get("started_at")), stamp(step.get("completed_at"))
    require(failed_window[1] <= started <= completed, "ACTIVATION_RECOVERY_TIME_MISMATCH")
    return started, completed, deployment_id


def verify_recovered_rollback(record, target, first, failed_window, request):
    require(isinstance(record, dict) and set(record) == {
        "run_id", "attempt", "job_id", "deployment_id", "version_id", "staged_version",
        "module_sha256", "created_on", "previous_deployment_id", "failed_run",
        "failed_job", "status", "enabled", "webhook_registered",
        "write_acknowledgement_verified", "disabled_probes_verified"},
        "ROLLBACK_RECOVERY_RECORD_REQUIRED")
    run_id, attempt, job_id = (record[k] for k in ("run_id", "attempt", "job_id"))
    require(all(positive_id(v) for v in (run_id, attempt, job_id))
            and attempt == 1 and record["version_id"] == INITIAL_VERSION
            and record["staged_version"] == target and record["module_sha256"] == INITIAL_DIGEST
            and record["previous_deployment_id"] == first[2]
            and record["failed_run"] == ROLLBACK_RUN and record["failed_job"] == ROLLBACK_JOB
            and record["status"] == "DISABLED_READBACK_VERIFIED"
            and record["enabled"] is False and record["webhook_registered"] is False
            and record["write_acknowledgement_verified"] is False
            and record["disabled_probes_verified"] is True,
            "ROLLBACK_RECOVERY_RECORD_MISMATCH")
    deployment_id, created = version_id(record["deployment_id"]), stamp(record["created_on"])
    require(first[1] <= failed_window[0] <= created <= failed_window[1]
            and deployment_id != first[2], "ROLLBACK_RECOVERY_CREATION_MISMATCH")
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and run.get("run_attempt") == attempt
            and run.get("workflow_id") == ROLLBACK_RECOVERY_WORKFLOW
            and run.get("path") == ROLLBACK_RECOVERY_PATH
            and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == REACTIVATION_SOURCE_SHA
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "ROLLBACK_RECOVERY_RUN_NOT_VERIFIED")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/" + str(attempt) + "/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and all(isinstance(j, dict) and j.get("run_id") == run_id
                    and j.get("run_attempt") == attempt and j.get("head_sha") == REACTIVATION_SOURCE_SHA
                    and j.get("status") == "completed" and j.get("conclusion") == "success"
                    for j in rows)
            and {j.get("name") for j in rows} == {"gate", "recovery"},
            "ROLLBACK_RECOVERY_JOBS_NOT_VERIFIED")
    job = next(j for j in rows if j["name"] == "recovery")
    require(job.get("id") == job_id, "ROLLBACK_RECOVERY_JOB_MISMATCH")
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            and len({s.get("name") for s in steps}) == len(steps),
            "ROLLBACK_RECOVERY_STEPS_NOT_VERIFIED")
    step = next((s for s in steps if s.get("name") == ROLLBACK_RECOVERY_STEP), {})
    require(step.get("status") == "completed" and step.get("conclusion") == "success",
            "ROLLBACK_RECOVERY_STEP_NOT_VERIFIED")
    started, completed = stamp(step.get("started_at")), stamp(step.get("completed_at"))
    require(failed_window[1] <= started <= completed, "ROLLBACK_RECOVERY_TIME_MISMATCH")
    return started, completed, deployment_id


def verify_cutover_provenance(target, main, *, record=TRIAL_RECORD, request=api, command=git,
                              provenance=verify_activation_provenance, origin=verify_failed_activation,
                              pinned_recovery=FIRST_ACTIVATION_RECOVERY,
                              pinned_rollback=ROLLBACK_RECOVERY_RECORD,
                              pinned_reactivation=REACTIVATION_RECORD,
                              rollback_origin=verify_failed_rollback):
    target = version_id(target)
    require(target == RECOVERY_RECORD["target_id"] and isinstance(main, str)
            and SHA.fullmatch(main), "EXACT_TARGET_AND_MAIN_REQUIRED")
    require(isinstance(record, dict) and set(record) == {
        "source_sha", "target_id", "digest", "recovery", "rollback_recovery", "reactivation"}
            and record["source_sha"] == REACTIVATION_SOURCE_SHA
            and record["target_id"] == target and record["digest"] == INITIAL_DIGEST,
            "TRIAL_EVIDENCE_REQUIRED")
    require(isinstance(pinned_recovery, dict) and record["recovery"] == pinned_recovery,
            "PINNED_ACTIVATION_RECOVERY_MISMATCH")
    require(isinstance(pinned_rollback, dict) and record["rollback_recovery"] == pinned_rollback,
            "PINNED_ROLLBACK_RECOVERY_MISMATCH")
    require(isinstance(pinned_reactivation, dict) and record["reactivation"] == pinned_reactivation,
            "PINNED_REACTIVATION_MISMATCH")
    require(command("rev-parse", "HEAD") == main
            and request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    history = command("rev-list", "--first-parent", main).splitlines()
    require(REACTIVATION_SOURCE_SHA in history and TRIAL_SHA in history
            and history.index(REACTIVATION_SOURCE_SHA) < history.index(TRIAL_SHA),
            "TRIAL_SOURCE_NOT_IN_MAIN")
    for sha, version in ((TRIAL_SHA, TRIAL_VERSION), (REACTIVATION_SOURCE_SHA, REACTIVATION_SOURCE_VERSION)):
        require(command("show", sha + ":VERSION") == version, "TRIAL_SOURCE_NOT_IN_MAIN")
        tag = request("git/ref/tags/v" + version).get("object", {})
        require(tag.get("type") == "commit" and tag.get("sha") == sha,
                "EXACT_MICROVERSION_TAG_REQUIRED")
        for wf in WORKFLOWS:
            exact_pass(sha, wf, request)
    evidence = provenance(target, main)
    require(isinstance(evidence, dict) and evidence.get("target") == target
            and evidence.get("module_sha256") == INITIAL_DIGEST,
            "TRIAL_STAGING_PROVENANCE_MISMATCH")
    failed_window = origin(main, request=request, command=command)
    first = verify_recovered_first_activation(record["recovery"], target, failed_window, request)
    rollback_window = rollback_origin(main, request=request, command=command)
    disabled = verify_recovered_rollback(record["rollback_recovery"], target, first, rollback_window, request)
    active = verify_trial_run(record["reactivation"], "activate", target, request)
    all_records = [record["recovery"], record["rollback_recovery"], record["reactivation"]]
    require(len({row["run_id"] for row in all_records}) == 3
            and len({row["job_id"] for row in all_records}) == 3
            and len({first[2], disabled[2], active[2]}) == 3
            and disabled[1] <= active[0], "TRIAL_SEQUENCE_MISMATCH")
    require(request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    return {"target": target, "module_sha256": INITIAL_DIGEST,
            "deployment_id": active[2], "trial_verified": True,
            "deployment_window": (active[0].isoformat(), active[1].isoformat())}


def verify_trial_deployment(read, target, deployment_id, *, window):
    """Tie canonical list/detail/list evidence to the reviewed reactivation."""
    target, deployment_id = version_id(target), version_id(deployment_id)
    def check(row):
        actual, created = identity(row)
        require(started <= created <= completed and actual == deployment_id and row.get("source") == "api"
                and row.get("strategy") == "percentage", "TRIAL_DEPLOYMENT_CHANGED")
        exact_traffic(row, target)
        return actual, created
    try:
        require(isinstance(window, (tuple, list)) and len(window) == 2, "TRIAL_DEPLOYMENT_CHANGED")
        started, completed = (stamp(value) for value in window)
        require(started <= completed, "TRIAL_DEPLOYMENT_CHANGED")
        first = check(latest_row(read))
        detail = check(read(DEPLOYMENTS + "/" + deployment_id).get("result"))
        last = check(latest_row(read))
        require(first == detail == last, "TRIAL_DEPLOYMENT_CHANGED")
    except Exception:
        raise Refuse("TRIAL_DEPLOYMENT_CHANGED") from None
    return True


def verify_registration_worker(read, target, main, secret, *, request=api,
                               provenance=verify_cutover_provenance,
                               inventory=None, verify=None):
    """Read-only bridge for the future protected cutover caller.

    Revalidate pinned trial history, exact inventory and deployment ID around
    every enabled-state probe. No valid update, no Cloudflare or Telegram write.
    The caller must invoke this again before and after registration.
    """
    from maximus_activation_entry import exact_inventory
    from maximus_activation_transport import verify_enabled_state
    target = version_id(target)
    require(target == RECOVERY_RECORD["target_id"] and isinstance(main, str)
            and SHA.fullmatch(main), "EXACT_TARGET_AND_MAIN_REQUIRED")
    inventory = exact_inventory if inventory is None else inventory
    verify = verify_enabled_state if verify is None else verify
    trial = provenance(target, main)
    require(isinstance(trial, dict) and trial.get("trial_verified") is True
            and trial.get("target") == target
            and trial.get("module_sha256") == INITIAL_DIGEST,
            "TRIAL_EVIDENCE_REQUIRED")
    deployment_id = version_id(trial.get("deployment_id"))
    def boundary():
        require(request("branches/main").get("commit", {}).get("sha") == main,
                "MAIN_MOVED")
        inventory(read, target)
        verify_trial_deployment(read, target, deployment_id, window=trial.get("deployment_window"))
    boundary()
    evidence = verify(read, target, secret, digest=INITIAL_DIGEST)
    expected = {"version": target, "module_sha256": INITIAL_DIGEST,
                "enabled": True, "bindings_verified": True,
                "namespace_verified": True, "unauthorized_status": 403,
                "authenticated_invalid_status": 400}
    require(isinstance(evidence, dict) and set(evidence) == set(expected)
            and all(type(evidence[k]) is type(v) and evidence[k] == v
                    for k, v in expected.items()), "WORKER_EVIDENCE_MISMATCH")
    boundary()
    return expected
