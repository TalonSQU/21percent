"""Provenance for the single initial staging incident, not a generic bypass.

The recovery record is pinned only from reviewed protected GET-only job logs.
The original failed stage remains failed. No record means activation is blocked.
"""
from maximus_deploy import require, exact_pass, WORKFLOWS
from maximus_stage import INITIAL_DIGEST
from maximus_version_safety import INITIAL_VERSION, version_id
from maximus_stage_recovery import STAGE_SHA, STAGE_RUN, STAGE_JOB, STAGE_START, STAGE_END, stamp, verify_failed_origin
from maximus_staging_provenance import verify_staging_provenance, positive_id
from repository_maintenance import REPO, SHA, api, git

RECOVERY_SHA = "ef03b6204ef979b8486a33ebffb5396a175f4cf1"
RECOVERY_WORKFLOW = 451021561
RECOVERY_PATH = ".github/workflows/maximus-recover-staged.yml"
RECOVERY_RECORD = None


def verify_recovered_provenance(target, main, *, record=RECOVERY_RECORD, request=api, command=git):
    target = version_id(target)
    require(target != INITIAL_VERSION and isinstance(main, str) and SHA.fullmatch(main),
            "EXACT_TARGET_AND_MAIN_REQUIRED")
    require(isinstance(record, dict) and set(record) == {"source_sha", "run_id",
            "attempt", "job_id", "initial_id", "target_id", "digest", "created",
            "failed_stage_run", "failed_stage_job"}, "RECOVERY_EVIDENCE_REQUIRED")
    run_id, attempt, job_id = (record[k] for k in ("run_id", "attempt", "job_id"))
    require(record["source_sha"] == RECOVERY_SHA
            and all(positive_id(v) for v in (run_id, attempt, job_id))
            and record["initial_id"] == INITIAL_VERSION and record["target_id"] == target
            and record["digest"] == INITIAL_DIGEST
            and record["failed_stage_run"] == STAGE_RUN and record["failed_stage_job"] == STAGE_JOB
            and stamp(STAGE_START) <= stamp(record["created"]) <= stamp(STAGE_END),
            "RECOVERY_EVIDENCE_MISMATCH")
    require(command("rev-parse", "HEAD") == main
            and request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    require(RECOVERY_SHA in command("rev-list", "--first-parent", main).splitlines()
            and command("show", RECOVERY_SHA + ":VERSION") == "0.1.95",
            "RECOVERY_SOURCE_NOT_IN_MAIN")
    tag = request("git/ref/tags/v0.1.95").get("object", {})
    require(tag.get("type") == "commit" and tag.get("sha") == RECOVERY_SHA,
            "EXACT_MICROVERSION_TAG_REQUIRED")
    verify_failed_origin(main, request, command)
    for source in (STAGE_SHA, RECOVERY_SHA):
        for workflow in WORKFLOWS:
            exact_pass(source, workflow, request)
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and run.get("run_attempt") == attempt and run.get("workflow_id") == RECOVERY_WORKFLOW
            and run.get("path") == RECOVERY_PATH and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == RECOVERY_SHA
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "RECOVERY_RUN_NOT_VERIFIED")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/" + str(attempt) + "/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and all(isinstance(j, dict) and j.get("run_id") == run_id
                    and j.get("run_attempt") == attempt and j.get("head_sha") == RECOVERY_SHA
                    and j.get("status") == "completed" and j.get("conclusion") == "success"
                    for j in rows)
            and {j.get("name") for j in rows} == {"gate", "recovery"}, "RECOVERY_JOBS_NOT_VERIFIED")
    job = next(j for j in rows if j["name"] == "recovery")
    require(job.get("id") == job_id, "RECOVERY_JOB_ID_MISMATCH")
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            and len({s.get("name") for s in steps}) == len(steps), "RECOVERY_STEPS_NOT_VERIFIED")
    step = next((s for s in steps if s.get("name") == "Recover exact staged UUID without Cloudflare writes"), {})
    require(step.get("status") == "completed" and step.get("conclusion") == "success",
            "RECOVERY_OPERATION_NOT_VERIFIED")
    require(request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    return {"target": target, "source_sha": RECOVERY_SHA, "run_id": run_id, "job_id": job_id,
            "attempt": attempt, "module_sha256": INITIAL_DIGEST, "recovered": True,
            "failed_stage_run": STAGE_RUN}


def verify_activation_provenance(target, main):
    # No fallback after any refusal; exactly one reviewed evidence route.
    if RECOVERY_RECORD is not None:
        return verify_recovered_provenance(target, main)
    return verify_staging_provenance(target, main)
