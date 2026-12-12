#!/usr/bin/env python3
"""MAXIMUS initial deployment; no Telegram credentials, no overwrite or rollback writes."""
import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from repository_maintenance import api, verified_workflow_run, REPO, SHA, VERSION, is_release_version

ROOT = Path(__file__).resolve().parents[1]
WORKER = "maximus-21percent"
WORKFLOWS = ("quality.yml", "portal-public.yml", "maximus-runtime.yml")
ID = re.compile(r"[0-9a-f]{32}")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
SUBDOMAIN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

class Refuse(Exception):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def require(condition, code):
    if not condition:
        raise Refuse(code)

def exact_pass(sha, workflow, request=api):
    def candidate(run):
        return (type(run.get("id")) is int and run["id"] > 0
                and verified_workflow_run(run, sha, workflow))
    scoped = request("actions/workflows/" + workflow + "/runs", branch="main",
                     event="push", head_sha=sha, status="success", per_page=100)
    for result in (scoped,):
        for run in result.get("workflow_runs", []):
            if candidate(run):
                detail = request("actions/runs/" + str(run["id"]))
                if detail.get("id") == run["id"] and candidate(detail):
                    return run["id"]
    for run in request("actions/runs", per_page=100).get("workflow_runs", []):
        if candidate(run):
            detail = request("actions/runs/" + str(run["id"]))
            if detail.get("id") == run["id"] and candidate(detail):
                return run["id"]
    raise Refuse("EXACT_CI_REQUIRED")

READBACK_WORKFLOW = REPO + "/.github/workflows/maximus-webhook-readback.yml@refs/heads/main"


def check_context(expected, env, local_sha, version, request=api, *, release_readback=False):
    require(bool(SHA.fullmatch(expected)), "INVALID_EXPECTED_SHA")
    require(env.get("GITHUB_REPOSITORY") == REPO and
            env.get("GITHUB_REF") == "refs/heads/main" and
            env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and
            env.get("GITHUB_SHA") == expected == local_sha, "TRUSTED_MAIN_REQUIRED")
    require(request("branches/main").get("commit", {}).get("sha") == expected,
            "MAIN_MOVED")
    require(isinstance(version, str) and VERSION.fullmatch(version), "INVALID_VERSION")
    if release_readback:
        require(env.get("GITHUB_ACTIONS") == "true"
                and env.get("GITHUB_WORKFLOW_REF") == READBACK_WORKFLOW
                and env.get("GITHUB_WORKFLOW_SHA") == expected,
                "TRUSTED_READBACK_WORKFLOW_REQUIRED")
    path = "git/ref/tags/v" + version
    tag = request(path).get("object", {})
    if release_readback and is_release_version(version):
        tag_sha = tag.get("sha")
        require(tag.get("type") == "tag" and isinstance(tag_sha, str)
                and SHA.fullmatch(tag_sha) and tag_sha != expected,
                "EXACT_ANNOTATED_RELEASE_TAG_REQUIRED")
        detail = request("git/tags/" + tag_sha)
        target = detail.get("object") or {}
        require(detail.get("sha") == tag_sha and detail.get("tag") == "v" + version
                and target.get("type") == "commit" and target.get("sha") == expected
                and isinstance(detail.get("message"), str) and detail["message"].strip(),
                "EXACT_ANNOTATED_RELEASE_TAG_REQUIRED")
    else:
        require(tag.get("type") == "commit" and tag.get("sha") == expected,
                "EXACT_MICROVERSION_TAG_REQUIRED")
    runs = [exact_pass(expected, wf, request) for wf in WORKFLOWS]
    if release_readback:
        require(request(path).get("object", {}) == tag
                and request("branches/main").get("commit", {}).get("sha") == expected,
                "READBACK_SOURCE_CHANGED")
    return runs

def gate(expected, *, release_readback=False):
    local = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    runs = check_context(expected, os.environ, local, (ROOT / "VERSION").read_text().strip(),
                         release_readback=release_readback)
    print("MAXIMUS_GATE_PASS", expected, "runs", *runs, flush=True)

def validate_config(config):
    # Initial-only deployment contract. Reject extra settings, routes, bindings or migrations.
    expected = {"name": WORKER, "main": "bot/cloudflare-worker.mjs",
        "compatibility_date": "2026-12-01", "workers_dev": True, "preview_urls": False,
        "observability": {"enabled": False}, "vars": {"MAXIMUS_ENABLED": "0"},
        "durable_objects": {"bindings": [{"name": "DELIVERY", "class_name": "MaximusDelivery"}]},
        "migrations": [{"tag": "v1", "new_sqlite_classes": ["MaximusDelivery"]}]}
    require(config == expected, "UNREVIEWED_WORKER_CONFIG")

class Cloudflare:
    def __init__(self, account, token):
        require(bool(ID.fullmatch(account)) and bool(token) and
                not any(c.isspace() for c in token), "CLOUDFLARE_CREDENTIALS_REQUIRED")
        self.base = "https://api.cloudflare.com/client/v4/accounts/" + account + "/workers/"
        self.token = token
        self.opener = build_opener(NoRedirect())

    def read(self, path):
        # Paths are constructed internally; never forward authorization on redirects.
        request = Request(self.base + path, headers={"Authorization": "Bearer " + self.token,
                          "Accept": "application/json", "User-Agent": "21percent-maximus"})
        try:
            with self.opener.open(request, timeout=20) as response:
                raw = response.read(4_000_001)
            require(len(raw) <= 4_000_000, "CLOUDFLARE_RESPONSE_TOO_LARGE")
            data = json.loads(raw)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            raise Refuse("CLOUDFLARE_HTTP_" + str(code)) from None
        except (URLError, TimeoutError, ValueError):
            raise Refuse("CLOUDFLARE_READ_FAILED") from None
        require(isinstance(data, dict) and data.get("success") is True
                and "result" in data, "CLOUDFLARE_INVALID_RESPONSE")
        return data

def inventory(read):
    count = None
    seen = set()
    for page in range(1, 101):
        data = read("workers?page=" + str(page) + "&per_page=100&order_by=name&order=asc")
        rows, info = data.get("result"), data.get("result_info")
        require(isinstance(rows, list) and isinstance(info, dict), "INCOMPLETE_INVENTORY")
        total = info.get("total_count")
        require(type(total) is int and 0 <= total <= 10000 and info.get("page") == page
                and len(rows) <= 100, "INCOMPLETE_INVENTORY")
        require(count is None or total == count, "INVENTORY_CHANGED")
        count = total
        for row in rows:
            require(isinstance(row, dict) and isinstance(row.get("name"), str)
                    and row["name"] and row["name"] not in seen, "INCOMPLETE_INVENTORY")
            seen.add(row["name"])
        require(len(seen) <= count, "INCOMPLETE_INVENTORY")
        if len(seen) == count:
            return WORKER in seen
        require(len(rows) == 100, "INCOMPLETE_INVENTORY")
    raise Refuse("INVENTORY_LIMIT")

def preflight(read):
    sub = read("subdomain").get("result", {}).get("subdomain")
    require(isinstance(sub, str) and bool(SUBDOMAIN.fullmatch(sub)), "WORKERS_DEV_SUBDOMAIN_REQUIRED")
    exists = inventory(read)
    return exists, "https://" + WORKER + "." + sub + ".workers.dev"

def active_version(read):
    result = read("scripts/" + WORKER + "/deployments?per_page=1").get("result")
    require(isinstance(result, dict), "DEPLOYMENT_READBACK_REQUIRED")
    deployments = result.get("deployments")
    require(isinstance(deployments, list) and bool(deployments), "DEPLOYMENT_READBACK_REQUIRED")
    versions = deployments[0].get("versions")
    require(isinstance(versions, list) and len(versions) == 1
            and versions[0].get("percentage") == 100, "UNEXPECTED_DEPLOYMENT_SPLIT")
    version = versions[0].get("version_id")
    require(isinstance(version, str) and bool(UUID.fullmatch(version)), "INVALID_VERSION_ID")
    return version

def disabled_state(read):
    settings = read("scripts/" + WORKER + "/settings").get("result")
    require(isinstance(settings, dict), "SETTINGS_READBACK_REQUIRED")
    bindings = settings.get("bindings")
    require(isinstance(bindings, list), "SETTINGS_READBACK_REQUIRED")
    flags = [b for b in bindings if b.get("name") == "MAXIMUS_ENABLED"]
    require(len(flags) == 1 and flags[0].get("type") == "plain_text"
            and flags[0].get("text") == "0", "WORKER_NOT_DISABLED")
    require(not any(b.get("name") in {"MAXIMUS_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET"} for b in bindings),
            "UNEXPECTED_TELEGRAM_BINDINGS")
    sub = read("scripts/" + WORKER + "/subdomain").get("result")
    require(isinstance(sub, dict) and sub.get("enabled") is True
            and sub.get("previews_enabled") is False, "ROUTE_READBACK_REQUIRED")
    return active_version(read)

 
PROBES = (("GET", "/", 404, b"Not found"),
          ("GET", "/telegram", 405, b"Method not allowed"),
          ("POST", "/telegram", 503, b"Unavailable"))
PROBE_AGENT = "21percent-MAXIMUS-verifier/1.0"


def public_probe(url, method, path, expected_status, expected_body, opener=None):
    """No credentials, no valid Telegram update, no redirect, bounded response."""
    request = Request(url + path, data=b"{}" if method == "POST" else None,
                      headers={"User-Agent": PROBE_AGENT, "Accept": "text/plain",
                               "Content-Type": "application/json"},
                      method=method)
    opener = opener if opener is not None else build_opener(NoRedirect())
    try:
        try:
            response = opener.open(request, timeout=15)
        except HTTPError as exc:
            response = exc
        with response:
            status = response.code
            body = response.read(4097)
            cache = response.headers.get("Cache-Control", "")
            no_store = "no-store" in {part.strip().lower() for part in cache.split(",")}
            challenge = response.headers.get("cf-mitigated", "").lower() == "challenge"
            error_1010 = bool(re.search(rb"\b(?:error\s*(?:code)?\s*[:#]?\s*1010|1010\s*:\s*access denied)\b", body, re.I))
            body_matches = body == expected_body
    except (URLError, TimeoutError, OSError):
        print("MAXIMUS_PROBE", method, path, "network_error", flush=True)
        return False
    passed = status == expected_status and body_matches and no_store and not challenge
    # Only bounded, non-secret observations. Never print an upstream error page,
    # response headers, arbitrary redirect target, request body or account ID.
    print("MAXIMUS_PROBE", method, path, "status", status,
          "body_matches", int(body_matches), "no_store", int(no_store),
          "challenge", int(challenge), "error_1010_marker", int(error_1010),
          "PASS" if passed else "FAIL", flush=True)
    return passed


def verify_disabled(read, url, probe=public_probe, sleep=time.sleep):
    version = disabled_state(read)
    print("MAXIMUS_DISABLED_METADATA_PASS", version, flush=True)
    # First deployment may need propagation. Repeat only synthetic public
    # probes, not the deployment. Recheck disabled state/active ID every round.
    for attempt in range(3):
        require(disabled_state(read) == version, "ACTIVE_VERSION_CHANGED")
        results = [probe(url, *case) for case in PROBES]
        require(disabled_state(read) == version, "ACTIVE_VERSION_CHANGED")
        if all(results):
            return version
        if attempt < 2:
            sleep(5 * (attempt + 1))
    raise Refuse("DISABLED_PUBLIC_PROBES_FAILED")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("gate", "gate-readback", "preflight", "verify-disabled", "first-deploy"))
    parser.add_argument("--expected-sha", required=True)
    args = parser.parse_args()
    if args.operation == "gate-readback":
        gate(args.expected_sha, release_readback=True)
        return
    gate(args.expected_sha)
    if args.operation == "gate":
        return
    validate_config(json.loads((ROOT / "wrangler.jsonc").read_text()))
    cf = Cloudflare(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
                    os.environ.get("CLOUDFLARE_API_TOKEN", ""))
    exists, url = preflight(cf.read)
    print("MAXIMUS_PREFLIGHT_PASS", "EXISTS" if exists else "ABSENT", flush=True)
    if args.operation == "preflight":
        if exists:
            print("CURRENT_VERSION", active_version(cf.read), flush=True)
        return
    if args.operation == "verify-disabled":
        require(exists, "WORKER_MISSING")
        version = verify_disabled(cf.read, url)
        print("MAXIMUS_DISABLED_READBACK_PASS", args.expected_sha, version, url, flush=True)
        return
    require(not exists, "EXISTING_WORKER_NOT_OVERWRITTEN")
    # Check main again immediately before the single write. No automatic retry.
    gate(args.expected_sha)
    result = subprocess.run([str(ROOT / "node_modules/.bin/wrangler"), "deploy",
                             "--config", "wrangler.jsonc"], cwd=ROOT, timeout=180,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    require(result.returncode == 0, "DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED")
    version = verify_disabled(cf.read, url)
    print("MAXIMUS_DISABLED_DEPLOY_PASS", args.expected_sha, version, url, flush=True)

if __name__ == "__main__":
    try:
        main()
    except Refuse as exc:
        print("MAXIMUS_REFUSED", str(exc), flush=True)
        raise SystemExit(1) from None
    except Exception:
        # Never publish API response, token, account ID, or raw exception.
        print("MAXIMUS_STOP_UNEXPECTED_ERROR_READBACK_REQUIRED", flush=True)
        raise SystemExit(1) from None
