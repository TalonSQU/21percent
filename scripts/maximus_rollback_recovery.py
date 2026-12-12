"""GET-only recovery of the ambiguous pre-webhook rollback. Never retry a write."""
import argparse
import json
import os

from maximus_deploy import Cloudflare, Refuse, require, gate, exact_pass, WORKFLOWS
from maximus_activate import DEPLOYMENTS, verified_telegram_absent
from maximus_activation_entry import exact_inventory, check_staged
from maximus_activation_recovery import deployment_record, read_exact_deployment, verify_failed_activation
from maximus_stage import INITIAL_DIGEST
from maximus_stage_recovery import stamp
from maximus_stage_transport import read_telegram_state
from maximus_recovered_provenance import RECOVERY_RECORD, verify_activation_provenance
from maximus_version_safety import INITIAL_VERSION, version_id, verify_initial_source_context
from repository_maintenance import REPO, SHA, api, git

ROLLBACK_SHA = "9d6cbadfa9aeb5f2b4db7488ab2fe7f83af029ee"
ROLLBACK_RUN = 49008057767
ROLLBACK_JOB = 150740307235
ROLLBACK_WORKFLOW = 451021560
ROLLBACK_PATH = ".github/workflows/maximus-cloud-activation.yml"
ROLLBACK_STEP = "Roll back to initial disabled version before webhook"
ROLLBACK_START = "2026-12-12T18:08:46Z"
ROLLBACK_END = "2026-12-12T18:09:16Z"
RECOVERY_RUN = 49007311037
RECOVERY_JOB = 150737877477
RECOVERY_WORKFLOW = 451356238
RECOVERY_PATH = ".github/workflows/maximus-activation-recovery.yml"
RECOVERY_STEP = "Recover active deployment without Cloudflare or Telegram writes"
PREVIOUS_DEPLOYMENT = "a8519a3d-25fa-4bb3-a76b-0cce62c8bc7b"
PREVIOUS_CREATED = "2026-12-12T17:26:04.223019+00:00"
TARGET = RECOVERY_RECORD["target_id"]


def historical_jobs(request, run_id, workflow_id, path, conclusion, job_name, job_id):
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and run.get("run_attempt") == 1 and run.get("workflow_id") == workflow_id
            and run.get("path") == path and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == ROLLBACK_SHA
            and run.get("status") == "completed" and run.get("conclusion") == conclusion
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "ROLLBACK_HISTORICAL_RUN_MISMATCH")
    jobs = request("actions/runs/" + str(run_id) + "/attempts/1/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 2 and isinstance(rows, list) and len(rows) == 2
            and all(isinstance(j, dict) and j.get("run_id") == run_id
                    and j.get("run_attempt") == 1 and j.get("head_sha") == ROLLBACK_SHA
                    and j.get("status") == "completed" for j in rows)
            and {j.get("name") for j in rows} == {"gate", job_name},
            "ROLLBACK_HISTORICAL_JOBS_MISMATCH")
    by_name = {j["name"]: j for j in rows}
    job = by_name[job_name]
    require(by_name["gate"].get("conclusion") == "success"
            and job.get("id") == job_id and job.get("conclusion") == conclusion,
            "ROLLBACK_HISTORICAL_JOBS_MISMATCH")
    steps = job.get("steps")
    require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps)
            and len({s.get("name") for s in steps}) == len(steps),
            "ROLLBACK_HISTORICAL_STEPS_MISMATCH")
    return {s["name"]: s for s in steps}


def verify_failed_rollback(main, *, request=api, command=git, first_origin=verify_failed_activation):
    require(isinstance(main, str) and SHA.fullmatch(main)
            and command("rev-parse", "HEAD") == main
            and request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    require(ROLLBACK_SHA in command("rev-list", "--first-parent", main).splitlines()
            and command("show", ROLLBACK_SHA + ":VERSION") == "0.1.97",
            "ROLLBACK_SOURCE_NOT_IN_MAIN")
    tag = request("git/ref/tags/v0.1.97").get("object", {})
    require(tag.get("type") == "commit" and tag.get("sha") == ROLLBACK_SHA,
            "EXACT_MICROVERSION_TAG_REQUIRED")
    for wf in WORKFLOWS:
        exact_pass(ROLLBACK_SHA, wf, request)
    first_window = first_origin(main, request=request, command=command)
    require(first_window[0] <= stamp(PREVIOUS_CREATED) <= first_window[1],
            "FIRST_ACTIVATION_CREATION_MISMATCH")
    recovered = historical_jobs(request, RECOVERY_RUN, RECOVERY_WORKFLOW, RECOVERY_PATH,
                                "success", "recovery", RECOVERY_JOB).get(RECOVERY_STEP, {})
    require(recovered.get("status") == "completed" and recovered.get("conclusion") == "success"
            and first_window[1] <= stamp(recovered.get("started_at"))
            <= stamp(recovered.get("completed_at")) <= stamp(ROLLBACK_START),
            "FIRST_ACTIVATION_RECOVERY_MISMATCH")
    steps = historical_jobs(request, ROLLBACK_RUN, ROLLBACK_WORKFLOW, ROLLBACK_PATH,
                            "failure", "activation", ROLLBACK_JOB)
    for name in ("Read-only Telegram readiness before activation",
                 "Inspect staged version without Telegram credentials",
                 "Activate exact staged version once", "Verify active version without bot token",
                 ROLLBACK_STEP):
        step = steps.get(name, {})
        require(step.get("status") == "completed"
                and step.get("conclusion") == ("failure" if name == ROLLBACK_STEP else "skipped"),
                "FAILED_ROLLBACK_STEPS_MISMATCH")
    step = steps[ROLLBACK_STEP]
    require(step.get("started_at") == ROLLBACK_START and step.get("completed_at") == ROLLBACK_END,
            "FAILED_ROLLBACK_TIME_MISMATCH")
    require(request("branches/main").get("commit", {}).get("sha") == main, "MAIN_MOVED")
    return stamp(ROLLBACK_START), stamp(ROLLBACK_END)


def recover_rollback(read, telegram, recheck, target, main, *,
                     origin=verify_failed_rollback, provenance=verify_activation_provenance,
                     inventory=exact_inventory, verify=check_staged):
    require(version_id(target) == TARGET, "EXACT_RECOVERED_TARGET_REQUIRED")
    started, completed = origin(main)
    proof = provenance(target, main)
    require(isinstance(proof, dict) and proof.get("target") == target
            and proof.get("module_sha256") == INITIAL_DIGEST, "STAGING_EVIDENCE_MISMATCH")
    recheck()
    inventory(read, target)
    def previous():
        created = stamp(PREVIOUS_CREATED)
        row = read(DEPLOYMENTS + "/" + PREVIOUS_DEPLOYMENT).get("result")
        require(deployment_record(row, target, created, created)
                == (PREVIOUS_DEPLOYMENT, created), "FIRST_ACTIVATION_DEPLOYMENT_MISMATCH")
    previous()
    before = read_exact_deployment(read, INITIAL_VERSION, started, completed)
    require(before[0] != PREVIOUS_DEPLOYMENT and before[1] > stamp(PREVIOUS_CREATED),
            "ROLLBACK_DEPLOYMENT_NOT_NEW")
    verified_telegram_absent(telegram())
    require(verify(read, target, digest=INITIAL_DIGEST) is True, "DISABLED_STATE_NOT_VERIFIED")
    verified_telegram_absent(telegram())
    inventory(read, target)
    previous()
    require(read_exact_deployment(read, INITIAL_VERSION, started, completed) == before,
            "DEPLOYMENT_CHANGED_DURING_RECOVERY")
    recheck()
    return {"version": INITIAL_VERSION, "staged_version": target,
            "module_sha256": INITIAL_DIGEST, "enabled": False,
            "deployment_id": before[0], "created_on": before[1].isoformat(),
            "previous_deployment_id": PREVIOUS_DEPLOYMENT,
            "failed_run": ROLLBACK_RUN, "failed_job": ROLLBACK_JOB,
            "status": "DISABLED_READBACK_VERIFIED", "webhook_registered": False,
            "write_acknowledgement_verified": False, "disabled_probes_verified": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--target-version", required=True)
    args = parser.parse_args()
    gate(args.expected_sha)
    verify_initial_source_context(args.expected_sha)
    cf = Cloudflare(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
                    os.environ.get("CLOUDFLARE_API_TOKEN", ""))
    def recheck():
        require(api("branches/main").get("commit", {}).get("sha") == args.expected_sha, "MAIN_MOVED")
    result = recover_rollback(cf.read,
        lambda: read_telegram_state(os.environ.get("MAXIMUS_BOT_TOKEN", ""), cf.opener),
        recheck, args.target_version, args.expected_sha)
    print("MAXIMUS_ROLLBACK_RECOVERY", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Refuse as exc:
        print("MAXIMUS_ROLLBACK_RECOVERY_REFUSED", str(exc), flush=True)
        raise SystemExit(1) from None
    except Exception:
        print("MAXIMUS_ROLLBACK_RECOVERY_UNEXPECTED_ERROR", flush=True)
        raise SystemExit(1) from None
