"""Admission for the first protected content-only upload, not activation.

The independently prepared 0.2.27 publication is pinned. Revalidate the
original issue/archive and regenerate it from that exact historical base;
compare the actual target Git bytes before allowing the separate stage job.
"""
import hashlib
import re
from datetime import datetime, timezone

from event_outcome_prepare import generate, download_archive, check_checkout
from event_outcome_source import verify_source, stamp
from maximus_content_scope import blob, entry, git as git_bytes
from maximus_deploy import REPO, SHA, require, check_context
from maximus_event_delta import RELEASE_BASE, RELEASE_EVENTS, screen_event_delta
from maximus_event_u06_origin import verify_u06_origin
from maximus_live_entry import owner_run
from maximus_migration_admission import exact_tag, verify_environment, verify_approval
from repository_maintenance import api, git

WORKFLOW = "maximus-event-236-stage.yml"
ENVIRONMENT = "maximus-migration-stage"
CONFIRMATION = "STAGE_MAXIMUS_EVENT_236_ONCE"
PROFILES = {
    "stage": (WORKFLOW, ENVIRONMENT, CONFIRMATION),
    "activate": ("maximus-event-236-activate.yml", "maximus-production", "ACTIVATE_MAXIMUS_EVENT_236_ONCE"),
    "rollback": ("maximus-event-236-rollback.yml", "maximus-production", "ROLLBACK_MAXIMUS_EVENT_236_ONCE"),
}
PREPARED_BASE = "85be9b016272ad0d59d42598c853d7425e728722"
PREPARED_VERSION = "0.2.27"
PREPARED_HTML = "f85f29babb8e5f4a7e2309e18af8ce6bb4d6219fa4f8af01d8eb823ed438332b"
SOURCE_BODY = "8dbaed4e58de97d37c1bb59287f0776678ed64460bd791b6a60c76789352fa1b"
SOURCE_UPDATED = "2026-12-14T09:29:07Z"
SOURCE_EXPIRES = "2026-12-21T09:29:15Z"
SOURCE_RECEIPT = {"issue": 236, "run": 49254653707, "artifact": 16734583258,
                  "sha256": "ef3ec42f4fe5c5d6f8fd0e93378e400e64ef01d412595e2f1ada9f1a17e85c34",
                  "base_sha": "8feb2f0b22b01021a4f36599bf7335c2f3ff45c8"}
U06_RUN = 49733404368
SOURCE_INPUTS = ("docs/portal/publications.mjs", "docs/portal/event-schedule.mjs",
    "research/approved.json", "scripts/event_outcome.mjs",
    "scripts/event_outcome_refresh.mjs", "scripts/event_outcome_publication.mjs",
    "scripts/event_outcome_prepare.mjs", "scripts/build_research_catalog.mjs",
    ".github/workflows/event-draft.yml", ".github/ISSUE_TEMPLATE/event-outcome.yml")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now_utc():
    return datetime.now(timezone.utc)


def source_boundary(sha, owner, request, clock):
    require(clock() < stamp(SOURCE_EXPIRES), "EVENT_SOURCE_EXPIRED")
    issue = request("issues/236")
    require(issue.get("number") == 236 and issue.get("state") == "open"
            and not issue.get("pull_request") and issue.get("author_association") == "OWNER"
            and issue.get("repository_url") == "https://api.github.com/repos/" + REPO
            and all((issue.get("user") or {}).get(k) == owner.get(k) for k in ("login", "id"))
            and issue.get("title") == "[ИТОГ] Лекция 13 декабря"
            and issue.get("updated_at") == SOURCE_UPDATED
            and isinstance(issue.get("body"), str)
            and digest(issue["body"].encode("utf-8")) == SOURCE_BODY,
            "EVENT_SOURCE_CHANGED")
    origin_path = "actions/runs/" + str(SOURCE_RECEIPT["run"])
    origin = request(origin_path)
    require(origin.get("id") == SOURCE_RECEIPT["run"]
            and origin.get("head_sha") == SOURCE_RECEIPT["base_sha"]
            and origin.get("event") == "issues" and origin.get("run_attempt") == 1
            and origin.get("status") == "completed" and origin.get("conclusion") == "success",
            "EVENT_SOURCE_RUN_CHANGED")
    listing = request(origin_path + "/artifacts", per_page=100)
    rows = listing.get("artifacts")
    require(listing.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1,
            "EVENT_SOURCE_ARTIFACT_REQUIRED")
    row = rows[0]
    require(row.get("id") == SOURCE_RECEIPT["artifact"]
            and row.get("name") == "club-event-draft-236" and row.get("size_in_bytes") == 685
            and row.get("digest") == "sha256:" + SOURCE_RECEIPT["sha256"]
            and row.get("expired") is False and row.get("expires_at") == SOURCE_EXPIRES,
            "EVENT_SOURCE_ARTIFACT_CHANGED")
    require(request("branches/main").get("commit", {}).get("sha") == sha,
            "EVENT_STAGE_MAIN_MOVED")
    return True


def verify_published_source(sha, version, data, request=api, command=git_bytes,
                            generator=generate, verifier=verify_source):
    require(isinstance(sha, str) and SHA.fullmatch(sha)
            and isinstance(version, str) and re.fullmatch(r"0\.2\.[0-9]{1,2}", version)
            and int(version.split(".")[-1]) > 27, "EVENT_STAGE_SOURCE_TARGET_REQUIRED")
    require(command("merge-base", PREPARED_BASE, sha).strip() == PREPARED_BASE.encode("ascii")
            and blob(sha, "VERSION", command) == (version + "\n").encode()
            and blob(PREPARED_BASE, "VERSION", command) == b"0.2.27\n",
            "EVENT_STAGE_PREPARED_BASE_REQUIRED")
    for path in SOURCE_INPUTS:
        require(entry(PREPARED_BASE, path, command) == entry(sha, path, command),
                "EVENT_STAGE_SOURCE_INPUT_CHANGED")
    old, new = (blob(commit, "docs/portal/content.mjs", command)
                for commit in (PREPARED_BASE, sha))
    require(old.count(b"0.2.27") == 2 and old.replace(b"0.2.27", version.encode()) == new,
            "EVENT_STAGE_CONTENT_PROJECTION_REQUIRED")
    require(screen_event_delta(RELEASE_BASE, sha, RELEASE_EVENTS, command)["status"]
            == "EVENT_DELTA_SOURCE_SCREENED", "EVENT_STAGE_DELTA_REQUIRED")
    source = verifier(data, SOURCE_RECEIPT, sha, request)
    require(source["evidence"]["source_sha256"] == SOURCE_BODY
            and source["evidence"]["current_sha"] == sha
            and source["evidence"]["publication_authorized"] is False
            and source["evidence"]["deployment_authorized"] is False,
            "EVENT_STAGE_SOURCE_REQUIRED")
    fields = ("number", "state", "repository_url", "author_association",
              "user", "title", "updated_at", "body")
    issue = {k: source["issue"][k] for k in fields}
    issue["user"] = {k: issue["user"][k] for k in ("id", "login")}
    config = {**source["config"], "baseSha": PREPARED_BASE}
    result = generator({"draft": source["draft"], "issue": issue, "config": config})
    publication, refresh = result["evidence"], result["refreshEvidence"]
    require(result["draft"] == {**source["draft"], "source": {
                **source["draft"]["source"], "baseSha": PREPARED_BASE}}
            and publication["status"] == "OUTCOME_PUBLICATION_PREPARED"
            and refresh["status"] == "OUTCOME_REFRESH_SCOPE_MATCH"
            and refresh["previousBaseSha"] == SOURCE_RECEIPT["base_sha"]
            and refresh["currentBaseSha"] == publication["baseSha"] == PREPARED_BASE
            and publication["sourceIssue"] == refresh["sourceIssue"] == 236
            and publication["sourceSha256"] == refresh["sourceSha256"] == SOURCE_BODY
            and refresh["originalDraftRevalidated"] is True
            and all(row.get("publicationAuthorized") is False
                    and row.get("deploymentAuthorized") is False for row in (publication, refresh)),
            "EVENT_STAGE_GENERATION_REQUIRED")
    registry, html = (result[k].encode("utf-8") for k in ("registryText", "index"))
    require(digest(registry) == publication["candidateEventsSha256"] == RELEASE_EVENTS
            and registry == blob(sha, "docs/portal/events.json", command)
            and digest(html) == publication["candidateIndexSha256"] == PREPARED_HTML
            and html.count(b"0.2.27") == 3
            and html.replace(b"0.2.27", version.encode()) == blob(sha, "docs/index.html", command),
            "EVENT_STAGE_PUBLICATION_BYTES_REQUIRED")
    require(verifier(data, SOURCE_RECEIPT, sha, request) == source,
            "EVENT_STAGE_SOURCE_DRIFT")
    return True


def admission(env, *, approved=False, request=api, command=git, ci=check_context,
              origin=verify_u06_origin, source=verify_published_source,
              download=download_archive, checkout=check_checkout, clock=now_utc, mode="stage"):
    """Expensive exact source/origin check once, live boundary on every call."""
    require(mode in PROFILES, "EVENT_STAGE_PROFILE_REQUIRED")
    workflow, environment, confirmation = PROFILES[mode]
    sha, rid = env.get("EXPECTED_SHA", ""), env.get("GITHUB_RUN_ID", "")
    require(isinstance(sha, str) and SHA.fullmatch(sha)
            and isinstance(rid, str) and re.fullmatch(r"[1-9][0-9]{0,19}", rid)
            and env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and env.get("GITHUB_SHA") == env.get("GITHUB_WORKFLOW_SHA") == sha
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + workflow + "@refs/heads/main"
            and env.get("GITHUB_RUN_ATTEMPT") == env.get("GITHUB_RUN_NUMBER") == "1"
            and env.get("EVENT_CONFIRMATION") == confirmation
            and command("rev-parse", "HEAD") == sha, "EVENT_STAGE_TRUSTED_WORKFLOW_REQUIRED")
    version = command("show", sha + ":VERSION")
    require(re.fullmatch(r"0\.2\.[0-9]{1,2}", version) and int(version.split(".")[-1]) > 27,
            "EVENT_STAGE_VERSION_REQUIRED")
    checkout(sha)
    rid = int(rid)
    owner = request("").get("owner") or {}
    wf = request("actions/workflows/" + workflow)
    wid = wf.get("id")
    require(type(wid) is int and wid > 0 and wf.get("state") == "active"
            and wf.get("path") == ".github/workflows/" + workflow, "EVENT_STAGE_WORKFLOW_REQUIRED")

    def boundary():
        run = request("actions/runs/" + str(rid))
        require(owner_run(run, sha, workflow, owner) and run.get("id") == rid
                and run.get("workflow_id") == wid, "EVENT_STAGE_OWNER_RUN_REQUIRED")
        history = request("actions/workflows/" + str(wid) + "/runs", per_page=100)
        rows = history.get("workflow_runs")
        require(history.get("total_count") == 1 and isinstance(rows, list)
                and len(rows) == 1 and rows[0].get("id") == rid, "EVENT_STAGE_HISTORY_REQUIRED")
        exact_tag(version, sha, request)
        exact_tag(PREPARED_VERSION, PREPARED_BASE, request)
        environment_id = verify_environment(owner, request, environment=environment)
        if approved:
            verify_approval(rid, owner, environment_id, request, environment=environment)
        if mode == "rollback":
            require(request("branches/main").get("commit", {}).get("sha") == sha,
                    "EVENT_STAGE_MAIN_MOVED")
            return True
        return source_boundary(sha, owner, request, clock)

    boundary()
    runs = ci(sha, env, sha, version, request)
    require(isinstance(runs, list) and len(set(runs)) == len(runs) == 3
            and all(type(run) is int and run > 0 for run in runs), "EVENT_STAGE_EXACT_CI_REQUIRED")
    proof = origin(sha, U06_RUN, request, command)
    require(proof.get("status") == "EVENT_U06_ORIGIN_VERIFIED"
            and proof.get("historical_workflow_verified") is True
            and proof.get("deployment_authorized") is False, "EVENT_STAGE_U06_REQUIRED")
    # Rollback must not depend on a still-open issue or expiring source ZIP.
    # Its separate caller verifies successful same-SHA stage and activation runs.
    if mode != "rollback":
        data = download(SOURCE_RECEIPT, env.get("GH_TOKEN", ""))
        require(source(sha, version, data, request) is True, "EVENT_STAGE_SOURCE_REQUIRED")
    checkout(sha)
    boundary()
    return boundary
