"""Read-only historical U06 origin gate for the first content rollout.

No deployment transport or CLI. GitHub run success proves execution of the
pinned acceptance workflow, not independent user delivery or current provider
state. A later protected caller must verify fresh source/build and admission.
"""
from maximus_deploy import SHA, require
from maximus_live_entry import owner_run
from maximus_migration_admission import exact_tag, job_set, success_step, verify_environment, verify_approval
from maximus_migration_acceptance_entry import WORKFLOW, ENVIRONMENT, VERSION, RESTORATION_WINDOW
from maximus_event_delta import RELEASE_BASE
from maximus_stage_recovery import stamp
from repository_maintenance import api, git

WORKFLOW_ID = 455029240
STEPS = (
    ("rebuild", "Verify exact owner admission before any cloud credentials"),
    ("rebuild", "Rebuild both exact modules and independently repeat candidate"),
    ("rebuild", "Transfer exact verified bytes only"),
    ("readback", "Download exact run artifact"),
    ("readback", "Verify recorded owner approval before cloud credentials"),
    ("readback", "Verify current Worker and Telegram without deployment writes"),
)


def verify_u06_origin(head, run_id, request=api, command=git):
    require(isinstance(head, str) and SHA.fullmatch(head)
            and type(run_id) is int and run_id > 0, "EVENT_U06_CONTEXT_REQUIRED")
    chain = command("rev-list", "--first-parent", head).splitlines()
    require(bool(chain) and chain[0] == head and RELEASE_BASE in chain
            and command("show", RELEASE_BASE + ":VERSION") == VERSION,
            "EVENT_U06_LINEAGE_REQUIRED")
    owner = request("").get("owner") or {}
    path = "actions/runs/" + str(run_id)

    def boundary():
        exact_tag(VERSION, RELEASE_BASE, request)
        wf = request("actions/workflows/" + WORKFLOW)
        require(wf.get("id") == WORKFLOW_ID and wf.get("state") == "active"
                and wf.get("path") == ".github/workflows/" + WORKFLOW,
                "EVENT_U06_WORKFLOW_REQUIRED")
        run = request(path)
        require(owner_run(run, RELEASE_BASE, WORKFLOW, owner, completed=True)
                and run.get("id") == run_id and run.get("workflow_id") == WORKFLOW_ID,
                "EVENT_U06_RUN_REQUIRED")
        history = request("actions/workflows/" + str(WORKFLOW_ID) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1
                and rows[0].get("id") == run_id, "EVENT_U06_HISTORY_REQUIRED")
        environment_id = verify_environment(owner, request, environment=ENVIRONMENT)
        require(verify_approval(run_id, owner, environment_id, request, environment=ENVIRONMENT) is True,
                "EVENT_U06_APPROVAL_REQUIRED")
        created, started, updated = (stamp(run.get(key)) for key in
                                     ("created_at", "run_started_at", "updated_at"))
        require(stamp(RESTORATION_WINDOW[1]) < created <= started <= updated,
                "EVENT_U06_RUN_TIME_REQUIRED")
        return created, started, updated, environment_id

    before = boundary()
    value = request(path + "/attempts/1/jobs", per_page=100)
    rows = value.get("jobs")
    require(isinstance(rows, list) and value.get("total_count") == len(rows) == 2
            and all(isinstance(row, dict) and type(row.get("id")) is int and row["id"] > 0
                    for row in rows), "EVENT_U06_JOB_SET_REQUIRED")
    ids = {row.get("name"): row["id"] for row in rows}
    require(set(ids) == {"rebuild", "readback"} and len(set(ids.values())) == 2,
            "EVENT_U06_JOB_SET_REQUIRED")

    def evidence():
        jobs = job_set(request, run_id, RELEASE_BASE, ids)
        times = tuple(stamp(success_step(jobs[name], step).get(key))
                      for name, step in STEPS for key in ("started_at", "completed_at"))
        require(times == tuple(sorted(times)) and before[1] <= times[0]
                and times[-1] <= before[2], "EVENT_U06_STEP_TIME_REQUIRED")
        return times

    times = evidence()
    require(boundary() == before and evidence() == times, "EVENT_U06_ORIGIN_CHANGED")
    return {"status": "EVENT_U06_ORIGIN_VERIFIED", "run_id": run_id,
            "readback_job_id": ids["readback"], "acceptance_sha": RELEASE_BASE,
            "target_sha": head, "readback_completed_at": times[-1].isoformat(),
            "historical_workflow_verified": True,
            "current_provider_state_verified": False,
            "real_delivery_independently_verified": False,
            "deployment_authorized": False}
