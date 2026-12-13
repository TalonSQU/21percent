#!/usr/bin/env python3
"""Trusted main-only maintenance. Never modify main or an existing tag."""
import argparse
import json
import os
import re
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

REPO = "TalonSQU/21percent"
DEFAULT = "main"
ANCHOR = "cc55348e13c8952bd45c6bc48737a6c9fa5a40f9"
# Explicit historical backfill: known main commits, previously verified/released.
HISTORICAL = {
    "0.0.0": "a216392805a7042054637b443f3e1f2d6a2e315f",
    "0.0.1": "4a2ffd3e77f6404ae4e63432d8d8e97faaa17a55",
    "0.0.2": "622345609ecde866dc801c851d8839302245df13",
    "0.0.3": "60975ed66d67c017289f1b73c6b9cbf7261e3345",
    "0.0.4": "ac76408a60b898dc1d9ccaf578f54d1a6f09ed35",
    "0.0.5": "2b2458ba757410aab13615a095bb52de5b036649",
    "0.0.6": "2ac63c961b50b13c567651f681ea8656dc5ea329",
    "0.0.7": "f62c597fcc709b31e2e4c36655d8110e6d89c000",
    "0.0.8": "f997c592c5c201d3a21d5420470ebc43354926b2",
    "0.0.9": "ee8037fc63726de9975a3dcae00f1878ea19ff7c",
    "0.0.10": "1a88fb5ae2ace7669781312574df236628522de5",
    "0.0.11": "412abadcbd42442572ca14a52f921de17ba826a8",
    "0.0.12": ANCHOR,
}
# Immutable squash commits merged without the required version prefix.
SUBJECT_EXCEPTIONS = {
    "0.0.31": ("87e8a40987c3fd4767c38c0df57c3d63f715e2d8", "0.0.31 — Уточнил блокчейн и токены цифрового рубля"),
    "0.1.23": ("3ad708414320030069752dd42aafcbed99e3525a", "Увеличены иллюстрации ARENA, MATRIX и OASIS"),
    "0.1.49": ("0f8f09a672677e236fee02d1e2fd71a942ece841", "Усилена иерархия вводной части SIGNAL ROOM"),
}
VERSION = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")
MANAGED = re.compile(r"(?:feature|design|qa|fix|docs|chore|release)/[A-Za-z0-9][A-Za-z0-9._/-]*\Z")
# Explicitly reviewed duplicate, not a general rule for closed PRs.
SUPERSEDED = {
    19: ("feature/unified-visual-research", "98ff4ee772b45231f2382ee5e5a828b6ec55012a", 18),
    # #98 changes only the upload-artifact pin, included unchanged in #99.
    98: ("dependabot/github_actions/actions/upload-artifact-7.0.2",
         "2477c5b3874584e2143b8c172d2560ce8ab966d1", 99),
}

# Owner explicitly cancelled this closed PR on 01.12.2026; exact immutable head only.
CANCELLED_HEADS = {66: "ad1423049f71391ade5a6a0ad83abbd0fbbbce70"}

# Owner requested cleanup after accepting SIGNAL-NAV (#193), 11.12.2026.
# Exact historical heads only. Archive the entire commit history, not just
# the already integrated artwork. Never apply this exception to a new head.
ARCHIVE_QA_ACCEPTED = "6a32d8c7364d00c6b295aec7a6b3641b84e49432"
ARCHIVE_QA_HEADS = {
    "qa/signal-room-environment": "d63d011a1b00a197b4d64d1c2428c700585589cc",
    "qa/signal-room-left-terrain": "8232a9c81ddf0c91c3ef6bbe2f0553b488fca96c",
    "qa/signal-room-matrix": "12ba23958a6d4206960b4d09c62980c3eb221f0f",
    "qa/signal-room-shortcuts": "2daf84543909748cc39f2dfa5ed10c969148ced2",
    "qa/signal-room-theme-budget": "b2f284cfbd9a404c47c7b6525ccf2fa9ae06c85b",
}

def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=90).strip()

def api(path, **params):
    token = os.environ["GH_TOKEN"]
    url = f"https://api.github.com/repos/{REPO}" + ("/" + path if path else "")
    if params:
        url += "?" + urlencode(params)
    request = Request(url, headers={"Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "21percent-maintenance"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                return json.load(response)
        except (HTTPError, URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError):
                exc.close()  # HTTPError owns a response body even on failure.
                if exc.code not in (429, 500, 502, 503, 504):
                    raise
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def pages(path, **params):
    for page in range(1, 101):
        items = api(path, per_page=100, page=page, **params)
        if not isinstance(items, list):
            raise RuntimeError("Expected paginated list")
        yield from items
        if len(items) < 100:
            return
    raise RuntimeError("Pagination limit; refusing incomplete inventory")

def ver(commit):
    return git("show", commit + ":VERSION")

def tree(commit):
    return git("rev-parse", commit + "^{tree}")

def first_parent_chain(tip):
    return git("rev-list", "--first-parent", tip).splitlines()

def eligible_branch(branch, pr, open_heads, main_trees, tree_of, merge_base_of):
    """Return reason only when a closed PR head is demonstrably integrated."""
    name = branch["name"]
    sha = branch["commit"]["sha"]
    if name == DEFAULT or branch.get("protected") or not MANAGED.fullmatch(name) or not SHA.fullmatch(sha):
        return None
    if name in open_heads or pr.get("state") != "closed":
        return None
    head, base = pr.get("head") or {}, pr.get("base") or {}
    if (head.get("repo") or {}).get("full_name") != REPO or (base.get("repo") or {}).get("full_name") != REPO:
        return None
    if head.get("ref") != name or head.get("sha") != sha or base.get("ref") != DEFAULT:
        return None
    try:
        head_tree = tree_of(sha)
        if pr.get("merged_at"):
            merge = pr.get("merge_commit_sha")
            if merge in main_trees and main_trees[merge][0] == head_tree:
                return "merged PR #" + str(pr["number"])
        # Exception: GitHub recorded main commit but not merged PR status.
        # Exact tree plus original merge base equals the main commit's parent.
        origin = merge_base_of(sha)
        if any(t == head_tree and parent == origin for t, parent in main_trees.values()):
            return "integrated identical tree, PR #" + str(pr["number"])
    except subprocess.CalledProcessError:
        return None
    return None

def superseded_branch(branch, pr, open_heads, main_trees, closed_prs, tree_of, quality_of):
    """Delete only an explicitly reviewed duplicate after its replacement passes main CI."""
    rule = SUPERSEDED.get(pr.get("number"))
    if not rule:
        return None
    name, sha, replacement = rule
    if (branch.get("name") != name or branch.get("commit", {}).get("sha") != sha
            or branch.get("protected") or name == DEFAULT or name in open_heads
            or pr.get("state") != "closed" or pr.get("merged_at")):
        return None
    def same_repo(p):
        return ((p.get("head", {}).get("repo") or {}).get("full_name") == REPO
                and (p.get("base", {}).get("repo") or {}).get("full_name") == REPO
                and p.get("base", {}).get("ref") == DEFAULT)
    if not same_repo(pr) or pr.get("head", {}).get("ref") != name or pr.get("head", {}).get("sha") != sha:
        return None
    successor = next((p for p in closed_prs if p.get("number") == replacement), None)
    if not successor or successor.get("state") != "closed" or not successor.get("merged_at") or not same_repo(successor):
        return None
    merge = successor.get("merge_commit_sha")
    if merge not in main_trees:
        return None
    try:
        if tree_of(successor["head"]["sha"]) != main_trees[merge][0] or not quality_of(merge):
            return None
    except (subprocess.CalledProcessError, KeyError, RuntimeError, HTTPError, URLError):
        return None
    return f"reviewed duplicate PR #{pr['number']} replaced by verified PR #{replacement}"

def cancelled_branch(branch, pr, open_heads):
    """Owner-approved cancellation, not a general permission to delete closed PRs."""
    sha = CANCELLED_HEADS.get(pr.get("number"))
    name = branch.get("name", "")
    if (not sha or not SHA.fullmatch(sha) or branch.get("commit", {}).get("sha") != sha
            or name == DEFAULT or not MANAGED.fullmatch(name) or branch.get("protected")
            or name in open_heads or pr.get("state") != "closed" or pr.get("merged_at")):
        return None
    head, base = pr.get("head") or {}, pr.get("base") or {}
    if (head.get("repo") or {}).get("full_name") != REPO or (base.get("repo") or {}).get("full_name") != REPO:
        return None
    if head.get("ref") != name or head.get("sha") != sha or base.get("ref") != DEFAULT:
        return None
    return f"owner cancelled PR #{pr['number']}"

def archive_qa_candidate(branch, open_heads, closed_candidates):
    """Only the five reviewed PR-less heads are eligible for archiving."""
    name = branch.get("name", "")
    expected = ARCHIVE_QA_HEADS.get(name)
    return bool(expected and branch.get("commit", {}).get("sha") == expected
                and not branch.get("protected") and name not in open_heads
                and not closed_candidates)

def archive_qa_gate(chain):
    """The accepted product must still be in main and its checks verified."""
    if ARCHIVE_QA_ACCEPTED not in chain:
        return False
    issue = api("issues/193")
    return (issue.get("state") == "closed" and issue.get("state_reason") == "completed"
            and quality_passed(ARCHIVE_QA_ACCEPTED) and public_passed(ARCHIVE_QA_ACCEPTED)
            and (chain[0] == ARCHIVE_QA_ACCEPTED
                 or (quality_passed(chain[0]) and public_passed(chain[0]))))

def archive_qa_head(name, sha):
    """Atomic archive creation + leased deletion; no force on the archive tag."""
    if ARCHIVE_QA_HEADS.get(name) != sha or not SHA.fullmatch(sha):
        raise ValueError("Unreviewed QA head")
    ref = "refs/heads/" + name
    archive = "refs/tags/archive/" + name
    before = current_tags().get(archive)
    if before is not None:
        if before != sha:
            raise RuntimeError("Archive tag conflict; branch untouched")
        return None  # A deliberately restored branch must not be deleted again.
    # Git's atomic push prevents deletion unless the archive ref can be created
    # in the same transaction. The exact branch lease rejects concurrent edits.
    # Never move an existing tag.
    push("--atomic", "--force-with-lease=" + ref + ":" + sha,
         "origin", sha + ":" + archive, ":" + ref)
    if current_tags().get(archive) != sha or git("ls-remote", "origin", ref):
        raise RuntimeError("Archive transaction not verified")
    return archive

def verified_commit_tree(sha):
    """Read immutable Git object metadata, including squash heads no longer on branches."""
    if not SHA.fullmatch(sha):
        raise RuntimeError("Invalid commit SHA")
    obj = api("git/commits/" + sha)
    tree_sha = (obj.get("tree") or {}).get("sha", "")
    if obj.get("sha") != sha or not SHA.fullmatch(tree_sha):
        raise RuntimeError("Remote commit tree verification failed")
    return tree_sha

def current_tags():
    out = git("ls-remote", "--tags", "origin")
    refs = {}
    for line in out.splitlines():
        sha, ref = line.split("\t", 1)
        refs[ref] = sha
    return refs

def is_release_version(version):
    if not VERSION.fullmatch(version):
        raise ValueError("Invalid version")
    major, minor, patch = map(int, version.split("."))
    return patch == 0 and (major != 0 or minor != 0)


def tag_status(refs, version, commit):
    ref = "refs/tags/v" + version
    if ref not in refs:
        return "missing"
    if is_release_version(version) and ref+"^{}" not in refs:
        return "conflict"  # Never rewrite a lightweight release tag.
    return "ok" if refs.get(ref+"^{}", refs[ref]) == commit else "conflict"

def tag_plan(chain, version_at, subject_at):
    chain_set = set(chain)
    root = HISTORICAL["0.0.0"]
    if not chain or chain[-1] != root or not subject_at(root).startswith("v0.0.0 "):
        raise RuntimeError("Historical root commit does not match main")
    # The exact initial commit predates VERSION. All later historical commits must have it.
    if any(sha not in chain_set or version_at(sha) != version
           for version, sha in HISTORICAL.items() if version != "0.0.0"):
        raise RuntimeError("Historical version map does not match main first-parent history")
    result = dict(HISTORICAL)
    previous = "0.0.12"
    newer = chain[:chain.index(ANCHOR)]
    for sha in reversed(newer):
        version = version_at(sha)
        if not VERSION.fullmatch(version):
            raise RuntimeError("Invalid VERSION at " + sha)
        if version == previous:
            continue
        if tuple(map(int, version.split("."))) <= tuple(map(int, previous.split("."))):
            raise RuntimeError("Version must increase: " + version)
        subject = subject_at(sha)
        subject_ok = subject.startswith("v" + version + " ") or SUBJECT_EXCEPTIONS.get(version) == (sha, subject)
        if version in result or not subject_ok:
            raise RuntimeError("Version commit requires unique matching subject: " + version)
        result[version] = sha
        previous = version
    return result

def exact_main_run(run, commit):
    return (run.get("head_sha") == commit and run.get("head_branch") == DEFAULT
            and run.get("event") == "push" and run.get("conclusion") == "success")

def verified_workflow_run(run, commit, workflow):
    return (exact_main_run(run, commit) and run.get("status") == "completed"
            and run.get("path") == ".github/workflows/" + workflow
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO)

def main_workflow_passed(commit, workflow):
    runs = api("actions/workflows/" + workflow + "/runs", branch=DEFAULT, event="push",
               head_sha=commit, status="success", per_page=100).get("workflow_runs", [])
    if any(type(r.get("id")) is int and r["id"] > 0
           and verified_workflow_run(r, commit, workflow) for r in runs if isinstance(r, dict)):
        return True
    # A missing scoped result must not prevent recovery if the exact completed
    # run is discoverable in the recent repository-wide listing. No approval
    # from a different workflow, branch, repository, SHA or event is accepted.
    recent = api("actions/runs", per_page=100).get("workflow_runs", [])
    for run in recent:
        run_id = run.get("id")
        if type(run_id) is not int or run_id <= 0 or not verified_workflow_run(run, commit, workflow):
            continue
        detail = api("actions/runs/" + str(run_id))
        if detail.get("id") == run_id and verified_workflow_run(detail, commit, workflow):
            print(f"VERIFIED {workflow} {commit} via exact run {run_id}", flush=True)
            return True
    return False

def quality_passed(commit):
    return main_workflow_passed(commit, "quality.yml")

def public_passed(commit):
    return main_workflow_passed(commit, "portal-public.yml")


def runtime_passed(commit):
    return main_workflow_passed(commit, "maximus-runtime.yml")


RELEASE_020_ACCEPTANCE = "release-020-acceptance.yml"
RELEASE_020_STEP = "Verify live update and owner acceptance"


def release_020_approved(commit, request=api):
    """Publication gate only; an offline build or a PR run is not approval.

    The dedicated main-only workflow must independently verify actual update,
    readback and explicit owner acceptance before its named step can pass.
    Absence of that workflow/evidence is a refusal, not an exception to waive.
    """
    if not isinstance(commit, str) or not SHA.fullmatch(commit):
        return False
    try:
        owner = request("").get("owner") or {}
        uid = owner.get("id")
        if owner.get("login") != REPO.split("/")[0] or type(uid) is not int or uid <= 0:
            return False
        def exact(run):
            return (isinstance(run, dict) and type(run.get("id")) is int and run["id"] > 0
                    and run.get("head_sha") == commit and run.get("head_branch") == DEFAULT
                    and run.get("event") == "workflow_dispatch"
                    and run.get("status") == "completed" and run.get("conclusion") == "success"
                    and type(run.get("run_attempt")) is int and run["run_attempt"] == 1
                    and run.get("path") == ".github/workflows/" + RELEASE_020_ACCEPTANCE
                    and (run.get("repository") or {}).get("full_name") == REPO
                    and (run.get("head_repository") or {}).get("full_name") == REPO
                    and all((run.get(key) or {}).get("id") == uid
                            and (run.get(key) or {}).get("login") == owner["login"]
                            for key in ("actor", "triggering_actor")))
        rows = request("actions/workflows/" + RELEASE_020_ACCEPTANCE + "/runs",
                       branch=DEFAULT, event="workflow_dispatch", head_sha=commit,
                       status="success", per_page=100).get("workflow_runs", [])
        for run in rows:
            if not exact(run):
                continue
            rid = run["id"]
            detail = request("actions/runs/" + str(rid))
            if not exact(detail) or detail["id"] != rid:
                continue
            jobs = request("actions/runs/" + str(rid) + "/attempts/1/jobs")
            items = jobs.get("jobs")
            if jobs.get("total_count") != 1 or not isinstance(items, list) or len(items) != 1:
                continue
            job = items[0]
            if (job.get("name") != "acceptance" or job.get("run_id") != rid
                    or job.get("head_sha") != commit or job.get("status") != "completed"
                    or job.get("conclusion") != "success"):
                continue
            steps = [s for s in job.get("steps", []) if s.get("name") == RELEASE_020_STEP]
            if len(steps) == 1 and steps[0].get("status") == "completed" and steps[0].get("conclusion") == "success":
                return True
    except HTTPError as exc:
        exc.close()
        if exc.code != 404:
            raise
    return False


def require_release_ci(version, commit, tip):
    # The historical v0.1.0 predates this workflow. Never reclassify that
    # already published release using a subsequently introduced gate.
    if commit != tip or not quality_passed(commit) or not public_passed(commit):
        raise RuntimeError("Release requires current main and exact quality/public PASS")
    if tuple(map(int, version.split("."))) >= (0, 2, 0) and not runtime_passed(commit):
        raise RuntimeError("Release requires exact MAXIMUS runtime PASS")
    if version == "0.2.0" and not release_020_approved(commit):
        raise RuntimeError("Release 0.2.0 requires independent live and owner acceptance")


def release_notes(version, commit):
    if not is_release_version(version) or not SHA.fullmatch(commit):
        raise ValueError("Invalid release target")
    # Only an explicit, reviewed release note in the exact commit permits publication.
    # Unlike the general git() helper, preserve the exact Markdown bytes.
    notes = subprocess.check_output(
        ["git", "show", commit + ":releases/v" + version + ".md"], timeout=90
    ).decode("utf-8")
    if not notes.startswith("# " + version + "\n") or len(notes.splitlines()) < 4:
        raise RuntimeError("Missing or incomplete release notes")
    return notes


def verify_release_tag(version, commit):
    if not is_release_version(version) or not SHA.fullmatch(commit):
        raise ValueError("Invalid release tag")
    refs = current_tags()
    if tag_status(refs, version, commit) != "ok":
        raise RuntimeError("Annotated release tag missing or conflicting")
    ref = "refs/tags/v" + version
    sha = refs[ref]
    if not SHA.fullmatch(sha) or sha == commit:
        raise RuntimeError("Expected annotated tag object")
    obj = api("git/tags/" + sha)
    target = obj.get("object") or {}
    if (obj.get("sha") != sha or obj.get("tag") != "v" + version
            or target.get("type") != "commit" or target.get("sha") != commit
            or not isinstance(obj.get("message"), str) or not obj["message"].strip()):
        raise RuntimeError("Release tag object verification failed")
    return sha


def find_release(version):
    matches = [r for r in pages("releases") if r.get("tag_name") == "v" + version]
    if len(matches) > 1:
        raise RuntimeError("Ambiguous release")
    return matches[0] if matches else None


def release_body_matches(body, notes):
    """Compare exact notes or their canonical POST body without one terminal LF.

    Keep every other character significant; never strip arbitrary whitespace.
    """
    return isinstance(body, str) and (body == notes or (
        notes.endswith("\n") and body == notes[:-1]))


def verify_release_record(record, version, notes):
    if not isinstance(record, dict):
        raise RuntimeError("Existing release differs; never overwrite: missing record")
    checks = {
        "tag_name": record.get("tag_name") == "v" + version,
        "name": record.get("name") == "v" + version,
        "draft": record.get("draft") is False,
        "prerelease": record.get("prerelease") is False,
        "body": release_body_matches(record.get("body"), notes),
        "published_at": bool(record.get("published_at")),
        "id": type(record.get("id")) is int and record["id"] > 0,
    }
    mismatches = [field for field, ok in checks.items() if not ok]
    if mismatches:
        raise RuntimeError("Existing release differs; never overwrite: " + ", ".join(mismatches))
    return record["id"]


def verify_historical_release(version, commit):
    """Read-only check against notes from the tagged commit, never current main."""
    return verify_release_record(find_release(version), version, release_notes(version, commit))


def publish_release(version, commit, tip, plan, opened):
    """Create-only release of the current, fully checked main. No tag-trigger dependency."""
    require_release_ci(version, commit, tip)
    if git("ls-remote", "origin", "refs/heads/main") != commit + "\trefs/heads/main":
        raise RuntimeError("Main changed before release")
    refs = current_tags()
    if any(tag_status(refs, v, sha) != "ok" for v, sha in plan.items()):
        raise RuntimeError("Release requires complete, matching version tags")
    tag_sha = verify_release_tag(version, commit)
    notes = release_notes(version, commit)
    existing = find_release(version)
    if existing is not None:
        return tag_sha, verify_release_record(existing, version, notes)
    if opened:
        raise RuntimeError("New release requires no open PRs")
    request = Request(f"https://api.github.com/repos/{REPO}/releases",
                      data=json.dumps({"tag_name": "v" + version, "target_commitish": commit,
                                       "name": "v" + version, "body": notes.removesuffix("\n"),
                                       "draft": False, "prerelease": False,
                                       "generate_release_notes": False}).encode("utf-8"),
                      headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                               "Accept": "application/vnd.github+json",
                               "Content-Type": "application/json",
                               "X-GitHub-Api-Version": "2022-11-28",
                               "User-Agent": "21percent-maintenance"},
                      method="POST")
    created_id = None
    try:
        with urlopen(request, timeout=20) as response:
            if response.status != 201:
                raise RuntimeError("Unexpected release create status")
            result = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        if isinstance(exc, HTTPError):
            exc.close()
        # No retry of a write; verify actual server state if the response was lost.
        record = find_release(version)
        if record is None:
            raise
    else:
        # A create acknowledgement identifies the record, not its final state.
        # Never accept a different tag or a different record ID from readback.
        if (not isinstance(result, dict) or result.get("tag_name") != "v" + version
                or type(result.get("id")) is not int or result["id"] <= 0):
            raise RuntimeError("Unexpected release create identity")
        created_id = result["id"]
        record = find_release(version)
    release_id = verify_release_record(record, version, notes)
    if created_id is not None and release_id != created_id:
        raise RuntimeError("Release ID changed after creation")
    if verify_release_tag(version, commit) != tag_sha:
        raise RuntimeError("Release tag changed")
    return tag_sha, release_id


def push(*args):
    subprocess.run(["git", "push", *args], check=True, timeout=90)


def create_historical_ref(version, commit):
    """Use the documented create-only REST endpoint with the existing token.

    The caller has already verified the main first-parent version plan and CI.
    Never retry a write, update a ref or escalate permissions on rejection.
    """
    if not VERSION.fullmatch(version) or not SHA.fullmatch(commit):
        raise ValueError("Invalid version or commit for historical tag")
    status = tag_status(current_tags(), version, commit)
    if status == "ok":
        return
    if status != "missing":
        raise RuntimeError("Historical tag conflict; existing ref untouched")
    ref = "refs/tags/v" + version
    request = Request(f"https://api.github.com/repos/{REPO}/git/refs",
                      data=json.dumps({"ref": ref, "sha": commit}).encode("utf-8"),
                      headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                               "Accept": "application/vnd.github+json",
                               "Content-Type": "application/json",
                               "X-GitHub-Api-Version": "2022-11-28",
                               "User-Agent": "21percent-maintenance"},
                      method="POST")
    try:
        with urlopen(request, timeout=20) as response:
            if response.status != 201:
                raise RuntimeError("Unexpected create-ref status")
            result = json.load(response)
    except (HTTPError, URLError, TimeoutError) as exc:
        if isinstance(exc, HTTPError):
            exc.close()
        # A concurrent creator or uncertain network result may have made the
        # exact tag. Inspect only; never perform a second write.
        if tag_status(current_tags(), version, commit) == "ok":
            return
        raise
    obj = result.get("object") or {}
    if result.get("ref") != ref or obj.get("type") != "commit" or obj.get("sha") != commit:
        raise RuntimeError("Unexpected create-ref response")
    if tag_status(current_tags(), version, commit) != "ok":
        raise RuntimeError("Historical tag verification failed")


def create_version_tag(version, commit, tip):
    """Select the transport without changing the existing acceptance rules."""
    if not VERSION.fullmatch(version) or not SHA.fullmatch(commit) or not SHA.fullmatch(tip):
        raise ValueError("Invalid version or commit")
    status = tag_status(current_tags(), version, commit)
    if status == "ok":
        if is_release_version(version):
            verify_release_tag(version, commit)
        return
    if status != "missing":
        raise RuntimeError("Tag conflict; existing ref untouched")
    if is_release_version(version):
        require_release_ci(version, commit, tip)
        release_notes(version, commit)
        ref = "refs/tags/v" + version
        # The isolated runner uses a local annotated tag, never force or update.
        git("-c", "user.name=21percent maintenance", "-c",
            "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "tag", "-a", "v" + version, commit, "-m",
            git("show", "-s", "--format=%s", commit))
        push("origin", ref + ":" + ref)
        verify_release_tag(version, commit)
    elif commit == tip:
        push("origin", commit + ":refs/tags/v" + version)
    else:
        create_historical_ref(version, commit)
    if tag_status(current_tags(), version, commit) != "ok":
        raise RuntimeError("Tag verification failed")

def summary(lines):
    for line in lines:
        print(line, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write("## Repository maintenance\n\n" + "\n".join("- " + x for x in lines) + "\n")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Create missing tags and delete proven-integrated branches")
    args = parser.parse_args()
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Maintenance is restricted to the canonical repository and main")
    meta = api("")
    if meta.get("default_branch") != DEFAULT:
        raise RuntimeError("Unexpected default branch")
    git("fetch", "--no-tags", "origin", "+refs/heads/*:refs/remotes/origin/*")
    tip = git("rev-parse", "refs/remotes/origin/main")
    chain = first_parent_chain(tip)
    plan = tag_plan(chain, ver, lambda c: git("show", "-s", "--format=%s", c))
    refs = current_tags()
    current_version = ver(tip)
    waiting_020 = current_version == '0.2.0' and not release_020_approved(tip)
    lines, errors = [], []
    for version, sha in plan.items():
        status = tag_status(refs, version, sha)
        if status == "ok":
            if is_release_version(version):
                try:
                    verify_release_tag(version, sha)
                except (RuntimeError, HTTPError, URLError, TimeoutError, ValueError) as exc:
                    errors.append(f"FAILED annotated tag v{version}: {exc}")
                    continue
                if sha != tip:
                    try:
                        release_id = verify_historical_release(version, sha)
                        lines.append(f"RELEASE_READBACK v{version} commit {sha} id {release_id}")
                    except (subprocess.SubprocessError, RuntimeError, HTTPError, URLError,
                            TimeoutError, ValueError) as exc:
                        errors.append(f"FAILED release readback v{version}: {exc}")
                        continue
            lines.append(f"OK tag v{version}")
        elif status == "conflict":
            errors.append(f"CONFLICT tag v{version}; existing ref untouched")
        elif version == "0.2.0" and sha == tip and waiting_020:
            lines.append("WAIT tag v0.2.0: independent live and owner acceptance not yet verified")
        elif version not in HISTORICAL and not quality_passed(sha):
            lines.append(f"WAIT tag v{version}: successful main quality run not yet available")
        elif not args.apply:
            lines.append(f"DRY RUN create v{version} -> {sha}")
        else:
            try:
                create_version_tag(version, sha, tip)
                lines.append(f"VERIFIED tag v{version} -> {sha}")
            except (subprocess.SubprocessError, RuntimeError, HTTPError, URLError, TimeoutError, ValueError) as exc:
                errors.append(f"FAILED tag v{version}: {exc}")
    # Never use untrusted PR code. Read metadata only from the canonical repo.
    branches = list(pages("branches"))
    opened = list(pages("pulls", state="open"))
    open_heads = {p["head"]["ref"] for p in opened if (p["head"].get("repo") or {}).get("full_name") == REPO}
    closed = list(pages("pulls", state="closed"))
    main_trees = {sha: (tree(sha), chain[i+1] if i+1<len(chain) else None)
                  for i, sha in enumerate(chain)}
    archive_gate = None
    for branch in branches:
        name, sha = branch["name"], branch["commit"]["sha"]
        if name == DEFAULT:
            continue
        candidates = [p for p in closed if (p.get("head") or {}).get("ref") == name]
        reason = next((r for p in candidates if (r := eligible_branch(branch,p,open_heads,main_trees,tree,
                      lambda c: git("merge-base",c,tip)))), None)
        if not reason:
            reason = next((r for p in candidates if (r := superseded_branch(branch,p,open_heads,main_trees,closed,verified_commit_tree,quality_passed))), None)
        if not reason:
            reason = next((r for p in candidates if (r := cancelled_branch(branch,p,open_heads))), None)
        archive_qa = False
        if not reason and archive_qa_candidate(branch, open_heads, candidates):
            try:
                if archive_gate is None:
                    archive_gate = not errors and archive_qa_gate(chain)
                if archive_gate:
                    archive_qa = True
                    reason = "accepted SIGNAL ROOM; exact head archived"
            except (subprocess.SubprocessError, RuntimeError, HTTPError, URLError, TimeoutError, ValueError) as exc:
                errors.append(f"FAILED archive gate {name}: {exc}")
        if not reason:
            lines.append(f"KEEP branch {name}: no safe integration or replacement proof")
            continue
        if not args.apply:
            action = "archive and delete" if archive_qa else "delete"
            lines.append(f"DRY RUN {action} {name}: {reason}")
            continue
        try:
            # Recheck all open PRs; lease protects against a concurrent head change.
            live = list(pages("pulls", state="open", head=REPO.split("/", 1)[0]+":"+name))
            if live:
                lines.append(f"KEEP branch {name}: open PR appeared")
                continue
            ref = "refs/heads/"+name
            remote = git("ls-remote", "origin", ref)
            if not remote:
                lines.append(f"OK branch {name}: already removed")
                continue
            if remote.split("\t",1)[0] != sha:
                lines.append(f"KEEP branch {name}: head changed")
                continue
            if archive_qa:
                if errors:
                    lines.append(f"KEEP branch {name}: unresolved maintenance errors")
                    continue
                fresh = api("branches/" + quote(name, safe=""))
                fresh_closed = list(pages("pulls", state="closed", head=REPO.split("/", 1)[0]+":"+name))
                if not archive_qa_candidate(fresh, set(), fresh_closed):
                    lines.append(f"KEEP branch {name}: archive eligibility changed")
                    continue
                # Fail closed if the exact accepted main or completed issue changed.
                if git("ls-remote", "origin", "refs/heads/main").split("\t", 1)[0] != tip:
                    lines.append(f"KEEP branch {name}: main changed")
                    continue
                issue = api("issues/193")
                if issue.get("state") != "closed" or issue.get("state_reason") != "completed":
                    lines.append(f"KEEP branch {name}: acceptance changed")
                    continue
                archive = archive_qa_head(name, sha)
                if archive is None:
                    lines.append(f"KEEP branch {name}: archive already exists; restored branch preserved")
                    continue
                lines.append(f"ARCHIVED {name} -> {archive} {sha}")
            else:
                push("--force-with-lease="+ref+":"+sha, "origin", ":"+ref)
                if git("ls-remote","origin",ref):
                    raise RuntimeError("Branch deletion not verified")
            lines.append(f"DELETED branch {name}: {reason}")
        except (subprocess.SubprocessError, RuntimeError, HTTPError, URLError, TimeoutError, ValueError) as exc:
            errors.append(f"FAILED branch {name}: {exc}")
    if is_release_version(current_version):
        if errors:
            errors.append("BLOCKED release: maintenance has unresolved errors")
        elif waiting_020:
            lines.append("WAIT release v0.2.0: independent live and owner acceptance not yet verified")
        elif args.apply:
            try:
                # Read live open PRs after branch maintenance.
                tag_sha, release_id = publish_release(current_version, tip, tip, plan,
                                                     list(pages("pulls", state="open")))
                lines.append(f"RELEASE_VERIFIED v{current_version} tag {tag_sha} commit {tip} id {release_id}")
            except (subprocess.SubprocessError, RuntimeError, HTTPError, URLError, TimeoutError, ValueError) as exc:
                errors.append(f"BLOCKED release v{current_version}: {exc}")
        else:
            lines.append(f"DRY RUN verify and publish v{current_version}")
    summary(lines + errors)
    if errors:
        raise SystemExit("Maintenance failed closed; see summary")

if __name__ == "__main__":
    main()
