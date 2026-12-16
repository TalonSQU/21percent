"""Prepare an outcome candidate from a pinned, independently verified source.

No Git writes, publication, cloud calls or deployment. Run from a reviewed
checkout with a trusted Git/Node installation and output directory outside Git.
"""
import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request
from event_outcome_source import verify_source, require, SHA, DIGEST, MAX_ZIP, positive
from maximus_deploy import NoRedirect
from repository_maintenance import api, REPO

ROOT = Path(__file__).resolve().parents[1]
MAX_PACKET = 131072
MAX_RESULT = 5_000_000


def digest(s):
    require(isinstance(s, str))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def archive_location(url):
    """Only documented Actions artifact storage hosts, not arbitrary redirects."""
    require(isinstance(url, str) and 0 < len(url) <= 8192
            and url.isascii() and all(32 < ord(c) < 127 for c in url))
    value = urlsplit(url)
    host = value.hostname or ""
    require(value.scheme == "https" and value.netloc == host
            and not value.fragment and value.path.startswith("/") and value.query
            and (host == "results-receiver.actions.githubusercontent.com"
                 or re.fullmatch(r"[a-z0-9]{3,24}\.blob\.core\.windows\.net", host)))
    return url


def download_archive(receipt, token, *, opener=None):
    """Fetch exact ZIP bytes without forwarding GitHub credentials or retrying.
    
    The caller still must run prepare/verify_source against current API state.
    No extraction, provider call, source authorization or publication here.
    """
    artifact = receipt.get("artifact")
    expected = receipt.get("sha256")
    require(positive(artifact) and artifact < 10**20
            and isinstance(expected, str) and DIGEST.fullmatch(expected)
            and isinstance(token, str) and 0 < len(token) <= 4096
            and token.isascii() and all(32 < ord(c) < 127 for c in token))
    client = opener if opener is not None else build_opener(ProxyHandler({}), NoRedirect())
    try:
        req = Request(f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact}/zip",
                      headers={"Authorization": "Bearer " + token,
                               "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28",
                               "User-Agent": "21percent-event-source"}, method="GET")
        try:
            with client.open(req, timeout=20):
                require(False)  # Only the documented 302 redirect is accepted.
        except HTTPError as redirect:
            try:
                require(redirect.code == 302)
                locations = redirect.headers.get_all("Location") or []
                require(len(locations) == 1)
                location = archive_location(locations[0])
            finally:
                redirect.close()
        # A new request intentionally has no Authorization, Cookie or Referer.
        # The opener refuses a second redirect, including HTTP downgrade.
        with client.open(Request(location, method="GET",
                         headers={"User-Agent": "21percent-event-source"}), timeout=20) as response:
            require(response.getcode() == 200)
            data = response.read(MAX_ZIP + 1)
        require(isinstance(data, bytes) and 0 < len(data) <= MAX_ZIP
                and hashlib.sha256(data).hexdigest() == expected)
        return data
    except HTTPError as exc:
        exc.close()
        raise ValueError("OUTCOME_DOWNLOAD_REFUSED") from None
    except (OSError, URLError, TimeoutError, ValueError):
        raise ValueError("OUTCOME_DOWNLOAD_REFUSED") from None


def child_env():
    # Allow only executable lookup, OS basics and locale. In particular no
    # Git routing, Node injection options, GH_TOKEN or cloud credentials.
    names = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "HOME",
             "USERPROFILE", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL"}
    return {k: v for k, v in os.environ.items() if k.upper() in names}


def generate(packet):
    raw = json.dumps(packet, ensure_ascii=False).encode("utf-8")
    require(len(raw) <= MAX_PACKET)
    result = subprocess.run(["node", str(ROOT / "scripts/event_outcome_prepare.mjs")],
                            cwd=ROOT, env=child_env(), input=raw,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=90, check=True)
    require(len(result.stdout) <= MAX_RESULT)
    return json.loads(result.stdout)


def prepare(data, receipt, current_sha, request=api, generator=generate, now=None):
    source = verify_source(data, receipt, current_sha, request, now)
    # Pass only the fields used by normalizeOutcome, not the entire API response.
    fields = ("number", "state", "repository_url", "author_association",
              "user", "title", "updated_at", "body")
    issue = {k: source["issue"][k] for k in fields}
    issue["user"] = {k: issue["user"][k] for k in ("id", "login")}
    packet = {"draft": source["draft"], "issue": issue, "config": source["config"]}
    result = generator(packet)
    evidence, refresh = result["evidence"], result["refreshEvidence"]
    expected_draft = {**source["draft"], "source": {
        **source["draft"]["source"], "baseSha": current_sha}}
    require(result["draft"] == expected_draft
            and evidence["status"] == "OUTCOME_PUBLICATION_PREPARED"
            and refresh["status"] == "OUTCOME_REFRESH_SCOPE_MATCH"
            and refresh["previousBaseSha"] == receipt["base_sha"]
            and refresh["currentBaseSha"] == evidence["baseSha"] == current_sha
            and evidence["sourceIssue"] == refresh["sourceIssue"] == receipt["issue"]
            and evidence["sourceSha256"] == refresh["sourceSha256"] == source["evidence"]["source_sha256"]
            and evidence["candidateEventsSha256"] == digest(result["registryText"])
            and evidence["candidateIndexSha256"] == digest(result["index"])
            and refresh["originalDraftRevalidated"] is True)
    for record in (source["evidence"], evidence, refresh):
        require(record.get("publicationAuthorized", record.get("publication_authorized")) is False
                and record.get("deploymentAuthorized", record.get("deployment_authorized")) is False)
    # No release authorization can be inferred from this result. Re-observe
    # source after the potentially slow local generation.
    last = verify_source(data, receipt, current_sha, request, now)
    require(last["draft"] == source["draft"] and last["config"] == source["config"]
            and last["evidence"] == source["evidence"]
            and all(last["issue"].get(k) == source["issue"].get(k) for k in fields))
    return {"status": "OUTCOME_CANDIDATE_PREPARED", "source": source["evidence"],
            "publication": evidence, "refresh": refresh,
            "registryText": result["registryText"], "index": result["index"],
            "publication_authorized": False, "deployment_authorized": False}


def check_checkout(expected):
    require(isinstance(expected, str) and SHA.fullmatch(expected))
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, env=child_env(), timeout=30)
    require(git("rev-parse", "HEAD").decode("ascii").strip() == expected
            and git("status", "--porcelain", "--untracked-files=no") == b"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--zip")
    source.add_argument("--download", action="store_true", help="Fetch exact original ZIP with GH_TOKEN; read-only")
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--artifact", type=int, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--current-sha", required=True)
    parser.add_argument("--tool-sha", required=True, help="Reviewed exact checkout for executing the tools")
    parser.add_argument("--output", required=True, help="New candidate JSON file outside Git")
    args = parser.parse_args()
    try:
        check_checkout(args.tool_sha)
        output = Path(args.output).resolve()
        require(ROOT != output and ROOT not in output.parents and not output.exists()
                and not Path(args.output).is_symlink())
        receipt = {k: getattr(args, k) for k in ("issue", "run", "artifact", "sha256", "base_sha")}
        if args.download:
            data = download_archive(receipt, os.environ.get("GH_TOKEN", ""))
        else:
            path = Path(args.zip)
            require(path.is_file() and not path.is_symlink())
            with path.open("rb") as stream:
                data = stream.read(MAX_ZIP + 1)
        result = prepare(data, receipt, args.current_sha)
        check_checkout(args.tool_sha)
        with output.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(result, out, ensure_ascii=False, sort_keys=True)
            out.write("\n")
    except Exception:
        print("OUTCOME_PREPARE_REFUSED", flush=True)
        raise SystemExit(1) from None
    print("OUTCOME_CANDIDATE_PREPARED", flush=True)


if __name__ == "__main__":
    main()
