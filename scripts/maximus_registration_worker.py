"""Read-only admission and Worker evidence for the protected webhook runner.

The manual workflow remains blocked until reviewed trial evidence is pinned.
A missing trial record or any prior registration run fails closed. Never prints secrets.
"""
import json
import os
import re
import sys
from maximus_deploy import Cloudflare, ROOT, Refuse, require, check_context
from maximus_cutover_provenance import verify_registration_worker, verify_cutover_provenance
from maximus_recovered_provenance import RECOVERY_RECORD
from maximus_stage import INITIAL_DIGEST
from repository_maintenance import REPO, SHA, api, git

WORKFLOW = ".github/workflows/maximus-webhook-registration.yml"
WORKFLOW_NAME = "maximus-webhook-registration.yml"
CONFIRMATION = "REGISTER_MAXIMUS_WEBHOOK_ONCE"

# Fixed categories only. Never print a free-form exception, upstream body,
# credential, URL, or user-supplied value, even if it looks like a reason.
REFUSAL_GROUPS = {
    "CONTEXT": frozenset({"EXACT_REGISTRATION_INPUT_REQUIRED",
        "TRUSTED_REGISTRATION_WORKFLOW_REQUIRED", "REGISTRATION_WORKFLOW_NOT_VERIFIED",
        "REGISTRATION_RUN_NOT_VERIFIED", "INVALID_REGISTRATION_ARGUMENTS"}),
    "HISTORY": frozenset({"REGISTRATION_HISTORY_REQUIRES_REVIEW"}),
    "SOURCE": frozenset({"MAIN_MOVED", "TRUSTED_MAIN_REQUIRED", "INVALID_EXPECTED_SHA",
        "INVALID_VERSION", "EXACT_MICROVERSION_TAG_REQUIRED", "TRIAL_SOURCE_NOT_IN_MAIN"}),
    "TRIAL": frozenset({"REGISTRATION_TRIAL_REQUIRED", "TRIAL_EVIDENCE_REQUIRED",
        "PINNED_ACTIVATION_RECOVERY_MISMATCH", "PINNED_ROLLBACK_RECOVERY_MISMATCH",
        "TRIAL_SEQUENCE_MISMATCH", "TRIAL_STAGING_PROVENANCE_MISMATCH",
        "TRIAL_RUN_NOT_VERIFIED", "TRIAL_OPERATION_NOT_VERIFIED",
        "ACTIVATION_RECOVERY_RUN_NOT_VERIFIED", "ROLLBACK_RECOVERY_RUN_NOT_VERIFIED",
        "ROLLBACK_RECOVERY_STEP_NOT_VERIFIED", "ACTIVATION_RECOVERY_STEP_NOT_VERIFIED",
        "FAILED_ROLLBACK_TIME_MISMATCH", "FAILED_ACTIVATION_TIME_MISMATCH"}),
    "DEPLOYMENT": frozenset({"TRIAL_DEPLOYMENT_CHANGED", "ACTIVE_VERSION_CHANGED",
        "UNEXPECTED_VERSION_INVENTORY", "DEPLOYMENT_READBACK_REQUIRED"}),
    "WORKER": frozenset({"WORKER_EVIDENCE_MISMATCH", "ENABLED_PROBE_FAILED",
        "ACTIVE_NAMESPACE_MISMATCH", "ROUTE_READBACK_REQUIRED", "INVALID_WEBHOOK_SECRET"}),
}


def refusal_category(error):
    if type(error) is Refuse and len(error.args) == 1 and type(error.args[0]) is str:
        for category, known in REFUSAL_GROUPS.items():
            if error.args[0] in known:
                return category
    return "UNKNOWN"


def check_registration_context(env, expected, target, *, request=api):
    require(isinstance(expected, str) and SHA.fullmatch(expected)
            and target == RECOVERY_RECORD["target_id"], "EXACT_REGISTRATION_INPUT_REQUIRED")
    run_id = env.get("GITHUB_RUN_ID", "")
    require(env.get("GITHUB_ACTIONS") == "true"
            and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_SHA") == expected
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/" + WORKFLOW + "@refs/heads/main"
            and env.get("GITHUB_WORKFLOW_SHA") == expected
            and env.get("GITHUB_RUN_ATTEMPT") == "1"
            and env.get("GITHUB_RUN_NUMBER") == "1"
            and isinstance(run_id, str) and re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
            and env.get("CUTOVER_CONFIRMATION") == CONFIRMATION,
            "TRUSTED_REGISTRATION_WORKFLOW_REQUIRED")
    run_id = int(run_id)
    workflow = request("actions/workflows/" + WORKFLOW_NAME)
    wf_id = workflow.get("id")
    require(type(wf_id) is int and wf_id > 0 and workflow.get("path") == WORKFLOW
            and workflow.get("state") == "active", "REGISTRATION_WORKFLOW_NOT_VERIFIED")
    history = request("actions/workflows/" + str(wf_id) + "/runs", per_page=100)
    rows = history.get("workflow_runs")
    # Conservative first-ever run only; even a prior failed/ambiguous dispatch
    # requires a separate reviewed recovery decision, never an automatic retry.
    require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and isinstance(rows[0], dict) and rows[0].get("id") == run_id
            and type(rows[0].get("run_number")) is int and rows[0]["run_number"] == 1,
            "REGISTRATION_HISTORY_REQUIRES_REVIEW")
    run = request("actions/runs/" + str(run_id))
    require(isinstance(run, dict) and run.get("id") == run_id
            and type(run.get("run_attempt")) is int and run["run_attempt"] == 1
            and type(run.get("run_number")) is int and run["run_number"] == 1
            and run.get("workflow_id") == wf_id
            and run.get("path") == WORKFLOW and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") == "main" and run.get("head_sha") == expected
            and run.get("status") == "in_progress" and run.get("conclusion") is None
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO,
            "REGISTRATION_RUN_NOT_VERIFIED")
    return True


def registration_admission(env, *, request=api, command=git, context=check_context,
                           provenance=verify_cutover_provenance):
    """No Cloudflare or Telegram credentials needed for the unprivileged gate."""
    expected = env.get("EXPECTED_SHA", "")
    target = env.get("TARGET_VERSION", "")
    check_registration_context(env, expected, target, request=request)
    context(expected, env, command("rev-parse", "HEAD"),
            (ROOT / "VERSION").read_text().strip(), request=request)
    result = provenance(target, expected)
    require(isinstance(result, dict) and result.get("trial_verified") is True
            and result.get("target") == target
            and result.get("module_sha256") == INITIAL_DIGEST,
            "REGISTRATION_TRIAL_REQUIRED")
    check_registration_context(env, expected, target, request=request)
    return True


def registration_worker(env, *, request=api, command=git, context=check_context,
                        cloud=Cloudflare, verify=verify_registration_worker):
    expected = env.get("EXPECTED_SHA", "")
    target = env.get("TARGET_VERSION", "")
    check_registration_context(env, expected, target, request=request)
    context(expected, env, command("rev-parse", "HEAD"),
            (ROOT / "VERSION").read_text().strip(), request=request)
    cf = cloud(env.get("CLOUDFLARE_ACCOUNT_ID", ""), env.get("CLOUDFLARE_API_TOKEN", ""))
    evidence = verify(cf.read, target, expected, env.get("TELEGRAM_WEBHOOK_SECRET", ""))
    check_registration_context(env, expected, target, request=request)
    return evidence


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--gate"]:
            registration_admission(os.environ)
            print("MAXIMUS_REGISTRATION_ADMISSION_PASS", flush=True)
        else:
            require(not sys.argv[1:], "INVALID_REGISTRATION_ARGUMENTS")
            # Only fixed Worker evidence fields; consumed by the Node parent.
            result = registration_worker(os.environ)
            print(json.dumps(result, sort_keys=True), flush=True)
    except Exception as exc:
        print("MAXIMUS_REGISTRATION_WORKER_REFUSED " + refusal_category(exc),
              file=sys.stderr, flush=True)
        raise SystemExit(1) from None
