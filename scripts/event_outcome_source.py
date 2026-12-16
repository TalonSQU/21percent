"""Read-only verification of an owner outcome draft against a pinned receipt.

The receipt is independently recorded before the check. API metadata is
read via the existing GitHub read-only transport. No download redirects,
cloud credentials, archive extraction, repository writes or authorization.
"""
import argparse
import hashlib
import io
import json
import re
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from repository_maintenance import REPO, api

MAX_ZIP = 65536
MAX_DRAFT = 32768
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
WORKFLOW = ".github/workflows/event-draft.yml"


def require(ok):
    if not ok:
        raise ValueError("OUTCOME_SOURCE_REFUSED")


def positive(value):
    return type(value) is int and value > 0


def stamp(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result)
        result[key] = value
    return result


def decode_draft(data):
    require(len(data) <= MAX_DRAFT)
    def invalid(_):
        require(False)
    draft = json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    require(isinstance(draft, dict) and draft.get("schema") == 1
            and draft.get("state") == "DRAFT" and draft.get("kind") == "event-outcome")
    return draft


def read_archive(data, expected):
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_ZIP
            and isinstance(expected, str) and DIGEST.fullmatch(expected)
            and hashlib.sha256(data).hexdigest() == expected)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        require(len(members) == 1)
        member = members[0]
        require(member.filename == member.orig_filename == "draft.json"
                and not member.is_dir() and not member.flag_bits & 1
                and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG)
                and member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and 0 < member.file_size <= MAX_DRAFT)
        with archive.open(member) as stream:
            raw = stream.read(MAX_DRAFT + 1)
            require(len(raw) == member.file_size and not stream.read(1))
    return decode_draft(raw)


def verify_source(data, receipt, current_sha, request=api, now=None):
    """Check trusted GitHub observations; semantic validation remains in Node."""
    issue_id, run_id, artifact_id = (receipt.get(k) for k in ("issue", "run", "artifact"))
    expected, old = receipt.get("sha256"), receipt.get("base_sha")
    require(all(positive(v) for v in (issue_id, run_id, artifact_id))
            and isinstance(old, str) and SHA.fullmatch(old)
            and isinstance(current_sha, str) and SHA.fullmatch(current_sha))
    draft = read_archive(data, expected)
    repo = request("")
    repo_id, owner = repo.get("id"), repo.get("owner") or {}
    require(repo.get("full_name") == REPO and positive(repo_id)
            and owner.get("login") == REPO.split("/")[0] and positive(owner.get("id")))
    def actor(person):
        return isinstance(person, dict) and all(person.get(k) == owner.get(k) for k in ("id", "login"))
    def boundary():
        require(request("branches/main").get("commit", {}).get("sha") == current_sha)
        issue = request("issues/" + str(issue_id))
        require(issue.get("number") == issue_id and issue.get("state") == "open"
                and not issue.get("pull_request") and issue.get("author_association") == "OWNER"
                and issue.get("repository_url") == "https://api.github.com/repos/" + REPO
                and actor(issue.get("user")) and isinstance(issue.get("title"), str)
                and issue["title"].startswith("[ИТОГ] ") and isinstance(issue.get("body"), str)
                and len(issue["body"]) <= 7000)
        source = draft.get("source")
        require(isinstance(source, dict) and source == {
            "repository": REPO, "issue": issue_id, "author": owner["login"],
            "authorId": owner["id"], "title": issue["title"], "updatedAt": issue["updated_at"],
            "sha256": hashlib.sha256(issue["body"].encode("utf-8")).hexdigest(), "baseSha": old})
        return issue
    issue = boundary()
    workflow = request("actions/workflows/event-draft.yml")
    run_path = "actions/runs/" + str(run_id)
    run = request(run_path)
    require(positive(workflow.get("id")) and workflow.get("state") == "active"
            and workflow.get("path") == WORKFLOW and run.get("id") == run_id
            and run.get("workflow_id") == workflow["id"] and run.get("path") == WORKFLOW
            and run.get("head_branch") == "main" and run.get("head_sha") == old
            and run.get("event") == "issues" and run.get("run_attempt") == 1
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and actor(run.get("actor")) and actor(run.get("triggering_actor"))
            and (run.get("repository") or {}).get("id") == repo_id
            and (run.get("head_repository") or {}).get("id") == repo_id)
    jobs = request(run_path + "/jobs", per_page=100)
    rows = jobs.get("jobs")
    require(jobs.get("total_count") == 1 and isinstance(rows, list) and len(rows) == 1)
    job = rows[0]
    require(job.get("name") == "prepare" and positive(job.get("id"))
            and job.get("run_id") == run_id and job.get("head_sha") == old
            and job.get("status") == "completed" and job.get("conclusion") == "success")
    steps = job.get("steps")
    require(isinstance(steps, list))
    def step(name, conclusion):
        matches = [s for s in steps if s.get("name") == name]
        require(len(matches) == 1 and matches[0].get("conclusion") == conclusion)
        return matches[0]
    checkout = step("Checkout trusted default branch", "success")
    step("Validate owner announcement and prepare draft", "skipped")
    prepare = step("Validate owner outcome and prepare draft", "success")
    upload = step("Preserve validated draft", "success")
    times = [stamp(issue["updated_at"]), stamp(run["created_at"])]
    times += [stamp(s[k]) for s in (checkout, prepare, upload) for k in ("started_at", "completed_at")]
    times.append(stamp(run["updated_at"]))
    require(times == sorted(times))
    listing = request(run_path + "/artifacts", per_page=100)
    artifacts = listing.get("artifacts")
    require(listing.get("total_count") == 1 and isinstance(artifacts, list) and len(artifacts) == 1)
    artifact = artifacts[0]
    now = datetime.now(timezone.utc) if now is None else now
    require(artifact.get("id") == artifact_id
            and artifact.get("name") == "club-event-draft-" + str(issue_id)
            and artifact.get("size_in_bytes") == len(data) and artifact.get("digest") == "sha256:" + expected
            and artifact.get("expired") is False
            and artifact.get("workflow_run") == {"id": run_id, "repository_id": repo_id,
                "head_repository_id": repo_id, "head_branch": "main", "head_sha": old}
            and stamp(upload["started_at"]) <= stamp(artifact["created_at"]) <= stamp(upload["completed_at"])
            and stamp(run["updated_at"]) <= now < stamp(artifact["expires_at"]))
    latest = boundary()
    require(all(latest.get(k) == issue.get(k) for k in ("number", "state", "title", "updated_at", "body", "user")))
    return {"draft": draft, "issue": latest, "config": {"repository": REPO, "owner": {
        "id": owner["id"], "login": owner["login"]}, "baseSha": current_sha},
        "evidence": {"status": "OUTCOME_SOURCE_CHECKED", "run": run_id, "job": job["id"],
            "artifact": artifact_id, "artifact_sha256": expected,
            "source_sha256": draft["source"]["sha256"], "base_sha": old,
            "current_sha": current_sha, "registry_semantics_verified": False,
            "publication_authorized": False, "deployment_authorized": False}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", required=True)
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--artifact", type=int, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--current-sha", required=True)
    parser.add_argument("--output", required=True, help="New local file outside Git; never overwrite")
    args = parser.parse_args()
    try:
        path = Path(args.zip)
        require(path.is_file() and not path.is_symlink())
        with path.open("rb") as stream:
            data = stream.read(MAX_ZIP + 1)
        receipt = {k: getattr(args, k) for k in ("issue", "run", "artifact", "sha256", "base_sha")}
        result = verify_source(data, receipt, args.current_sha)
        # Caller supplies a trusted output directory. Exclusive create only.
        with Path(args.output).open("x", encoding="utf-8", newline="\n") as out:
            json.dump(result, out, ensure_ascii=False, sort_keys=True)
            out.write("\n")
    except Exception:
        print("OUTCOME_SOURCE_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("OUTCOME_SOURCE_CHECKED", flush=True)


if __name__ == "__main__":
    main()
