"""Evidence and admission for the first architecture-only staging operation.
No cloud writes, credentials or deploy entrypoint in this module.
A subsequent protected caller must use approved=True immediately before writes.
"""
import re
from pathlib import Path
from maximus_deploy import REPO, SHA, require, check_context
from maximus_live_entry import owner_run
from maximus_stage_recovery import stamp
from maximus_module_migration import source_bridge
from repository_maintenance import api, git, verified_workflow_run

VERSION = "0.2.13"
WORKFLOW = "maximus-migration-stage.yml"
ENVIRONMENT = "maximus-migration-stage"
CONFIRMATION = "STAGE_MAXIMUS_MIGRATION_ONCE"
SNAPSHOT_SHA = "8feb2f0b22b01021a4f36599bf7335c2f3ff45c8"
SNAPSHOT_RUN = 49248484859
SNAPSHOT_WORKFLOW = "maximus-live-snapshot.yml"
SNAPSHOT_JOBS = {"rebuild": 151512316765, "readback": 151512585659}
TRANSITION_SHA = "0c2c45f6401831cd6995f9d8456d791d26b42921"
TRANSITION_RUN = 49255129443
TRANSITION_JOB = 151534713974
ROOT = Path(__file__).resolve().parents[1]


def exact_tag(version, sha, request):
    obj = request("git/ref/tags/v" + version).get("object") or {}
    require(obj.get("type") == "commit" and obj.get("sha") == sha, "MIGRATION_ORIGIN_TAG_REQUIRED")


def job_set(request, run, sha, expected):
    value = request("actions/runs/" + str(run) + "/attempts/1/jobs", per_page=100)
    rows = value.get("jobs")
    require(isinstance(rows, list) and value.get("total_count") == len(rows) == len(expected),
            "MIGRATION_ORIGIN_JOBS_REQUIRED")
    result = {}
    for row in rows:
        name = row.get("name")
        require(name in expected and name not in result and row.get("id") == expected[name]
                and row.get("run_id") == run and row.get("run_attempt") == 1
                and row.get("head_sha") == sha and row.get("status") == "completed"
                and row.get("conclusion") == "success", "MIGRATION_ORIGIN_JOB_REQUIRED")
        result[name] = row
    return result


def success_step(job, name):
    rows = [step for step in job.get("steps", []) if step.get("name") == name]
    require(len(rows) == 1 and rows[0].get("status") == "completed"
            and rows[0].get("conclusion") == "success", "MIGRATION_ORIGIN_STEP_REQUIRED")
    return rows[0]


def verify_origins(head, owner, request=api, command=git):
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(SNAPSHOT_SHA in chain and TRANSITION_SHA in chain
            and chain.index(TRANSITION_SHA) < chain.index(SNAPSHOT_SHA),
            "MIGRATION_ORIGIN_LINEAGE_REQUIRED")
    for version, sha in (("0.2.10", SNAPSHOT_SHA), ("0.2.11", TRANSITION_SHA)):
        require(command("show", sha + ":VERSION") == version, "MIGRATION_ORIGIN_VERSION_REQUIRED")
        exact_tag(version, sha, request)
    run = request("actions/runs/" + str(SNAPSHOT_RUN))
    wf = request("actions/workflows/" + SNAPSHOT_WORKFLOW)
    require(owner_run(run, SNAPSHOT_SHA, SNAPSHOT_WORKFLOW, owner, completed=True, first=False)
            and run.get("id") == SNAPSHOT_RUN and run.get("workflow_id") == wf.get("id") == 453126204
            and wf.get("path") == ".github/workflows/" + SNAPSHOT_WORKFLOW,
            "MIGRATION_U02_ORIGIN_REQUIRED")
    jobs = job_set(request, SNAPSHOT_RUN, SNAPSHOT_SHA, SNAPSHOT_JOBS)
    built = success_step(jobs["rebuild"], "Rebuild exact accepted historical module in isolated worktree")
    uploaded = success_step(jobs["rebuild"], "Transfer only verified accepted bytes")
    verified = success_step(jobs["readback"], "Recheck trusted source and protected environment without cloud credentials")
    read = success_step(jobs["readback"], "Read accepted enabled Worker and Telegram configuration without writes")
    times = [stamp(step[key]) for step in (built, uploaded, verified, read)
             for key in ("started_at", "completed_at")]
    require(times == sorted(times), "MIGRATION_U02_CHRONOLOGY_REQUIRED")
    runtime = request("actions/runs/" + str(TRANSITION_RUN))
    require(runtime.get("id") == TRANSITION_RUN and runtime.get("run_attempt") == 1
            and verified_workflow_run(runtime, TRANSITION_SHA, "maximus-runtime.yml"),
            "MIGRATION_TRANSITION_ORIGIN_REQUIRED")
    jobs = job_set(request, TRANSITION_RUN, TRANSITION_SHA, {"runtime": TRANSITION_JOB})
    success_step(jobs["runtime"], "Rebuild accepted source and repeat exact migration candidate without cloud access")
    return True


def verify_environment(owner, request=api):
    path = "environments/" + ENVIRONMENT
    profile = request(path)
    ident = profile.get("id")
    require(type(ident) is int and ident > 0 and profile.get("name") == ENVIRONMENT
            and profile.get("deployment_branch_policy") ==
                {"protected_branches": False, "custom_branch_policies": True}
            and profile.get("can_admins_bypass", False) is False,
            "MIGRATION_ENVIRONMENT_REQUIRED")
    rules = profile.get("protection_rules")
    require(isinstance(rules, list) and all(isinstance(row, dict)
            and row.get("type") in ("required_reviewers", "branch_policy") for row in rules),
            "MIGRATION_ENVIRONMENT_RULES_REQUIRED")
    reviewers = [row for row in rules if row.get("type") == "required_reviewers"]
    require(len(reviewers) == 1 and reviewers[0].get("prevent_self_review") is False,
            "MIGRATION_ENVIRONMENT_REVIEW_REQUIRED")
    members = reviewers[0].get("reviewers")
    require(isinstance(members, list) and len(members) == 1
            and members[0].get("type") == "User"
            and all((members[0].get("reviewer") or {}).get(key) == owner.get(key)
                    for key in ("id", "login")), "MIGRATION_ENVIRONMENT_REVIEW_REQUIRED")
    policy = request(path + "/deployment-branch-policies", per_page=100)
    rows = policy.get("branch_policies")
    require(policy.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
            and rows[0].get("name") == "main" and rows[0].get("type") == "branch",
            "MIGRATION_ENVIRONMENT_MAIN_REQUIRED")
    return ident


def verify_approval(run_id, owner, environment_id, request=api):
    # This endpoint reports a recorded owner review, not merely configured reviewers.
    rows = request("actions/runs/" + str(run_id) + "/approvals")
    require(isinstance(rows, list) and len(rows) == 1, "MIGRATION_APPROVAL_REQUIRED")
    row = rows[0]
    environments = row.get("environments")
    require(row.get("state") == "approved" and all((row.get("user") or {}).get(k) == owner.get(k)
            for k in ("id", "login")) and isinstance(environments, list) and len(environments) == 1
            and environments[0].get("id") == environment_id
            and environments[0].get("name") == ENVIRONMENT, "MIGRATION_APPROVAL_REQUIRED")
    return True


def admit(env, *, approved=False, request=api, command=git, ci=check_context,
          bridge=source_bridge, version=None):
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
            and command("rev-parse", "HEAD") == sha, "MIGRATION_TRUSTED_WORKFLOW_REQUIRED")
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + WORKFLOW)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("state") == "active"
            and wf.get("path") == ".github/workflows/" + WORKFLOW,
            "MIGRATION_WORKFLOW_REQUIRED")
    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, WORKFLOW, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "MIGRATION_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == rid, "MIGRATION_HISTORY_REVIEW_REQUIRED")
        require(request("branches/main").get("commit", {}).get("sha") == sha,
                "MIGRATION_MAIN_MOVED")
        exact_tag(VERSION, sha, request)
        environment_id = verify_environment(owner, request)
        if approved:
            verify_approval(rid, owner, environment_id, request)
    boundary()
    verify_origins(sha, owner, request, command)
    result = bridge(sha)
    require(result.get("status") == "MIGRATION_SOURCE_MATCH" and result.get("target_sha") == sha
            and result.get("deployment_authorized") is False, "MIGRATION_SOURCE_BRIDGE_REQUIRED")
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(runs) == 3
            and all(type(value) is int and value > 0 for value in runs),
            "MIGRATION_EXACT_CI_REQUIRED")
    boundary()
    return True
