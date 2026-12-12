"""Initial MAXIMUS staging transport. Exact active baseline, no traffic switch.

Production entrypoint is manual-only and gated on exact reviewed main.
The default inspection mode has no access to Telegram credentials.
"""
import argparse
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request

from maximus_deploy import (Cloudflare, WORKER, require, Refuse, gate, preflight,
                            disabled_state, active_version, verify_disabled)
from maximus_version_safety import INITIAL_VERSION, verify_initial_source_context, version_id
from maximus_stage import (INITIAL_DIGEST, TOKEN, SECRET, stage_once, bindings_by_name,
                           runtime_contract, exact_module)
from maximus_activate import APPROVED_URL, verified_telegram_absent
from repository_maintenance import api

VERSIONS = "workers/" + WORKER + "/versions"


def initial_only_inventory(read):
    data = read(VERSIONS + "?page=1&per_page=20")
    rows, info = data.get("result"), data.get("result_info")
    require(isinstance(rows, list) and isinstance(info, dict)
            and info.get("page") == 1 and info.get("total_count") == 1
            and len(rows) == 1 and isinstance(rows[0], dict)
            and rows[0].get("id") == INITIAL_VERSION,
            "UNKNOWN_OR_EXISTING_STAGED_VERSION")
    return True


def diagnostic_profile(result):
    # A few fixed-category fields only. Never print version JSON, code, env,
    # namespace identifier, author, secret values or Cloudflare error text.
    if not isinstance(result, dict):
        return {"metadata": "missing"}
    bindings = result.get("bindings")
    do = next((b for b in bindings if isinstance(b, dict) and b.get("name") == "DELIVERY"), {}) if isinstance(bindings, list) else {}
    namespace = do.get("namespace_id")
    from maximus_deploy import ID
    return {"bindings_count": len(bindings) if isinstance(bindings, list) else -1,
            "namespace_format_ok": isinstance(namespace, str) and ID.fullmatch(namespace) is not None,
            "legacy_migration_v1": result.get("migration_tag") == "v1",
            "exports_present": bool(result.get("exports")),
            "cache_present": bool(result.get("cache_options")),
            "placement_present": bool(result.get("placement")),
            "limits_present": result.get("limits") is not None,
            "standard_usage": result.get("usage_model") in (None, "standard")}


def inspect_initial(read, *, digest=INITIAL_DIGEST, emit=lambda _: None):
    exists, url = preflight(read)
    require(exists and url + "/telegram" == APPROVED_URL, "APPROVED_WORKER_REQUIRED")
    require(disabled_state(read) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    initial_only_inventory(read)
    result = read(VERSIONS + "/" + INITIAL_VERSION + "?include=modules").get("result")
    emit(diagnostic_profile(result))
    require(isinstance(result, dict) and result.get("id") == INITIAL_VERSION,
            "INITIAL_VERSION_REQUIRED")
    namespace = bindings_by_name(result, False)
    settings = read("scripts/" + WORKER + "/settings").get("result")
    # Independent active script readback must name the same DO namespace.
    require(bindings_by_name(settings, False) == namespace, "ACTIVE_NAMESPACE_MISMATCH")
    runtime_contract(result, initial=True)
    exact_module(result, INITIAL_VERSION, digest)
    require(disabled_state(read) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    return url


class StagingCloudflare(Cloudflare):
    def create_version(self, path, payload):
        require(path == VERSIONS and isinstance(payload, dict)
                and payload.get("deploy") is False
                and set(payload) <= {"deploy", "main_module", "modules",
                                     "compatibility_date", "compatibility_flags",
                                     "bindings", "limits", "usage_model"},
                "UNAPPROVED_STAGE_WRITE")
        body = {key: value for key, value in payload.items() if key != "deploy"}
        # GA REST API defines deploy as a query parameter, not a JSON body field.
        request = Request(self.base + VERSIONS + "?deploy=false",
                          data=json.dumps(body, separators=(",", ":")).encode(),
                          headers={"Authorization": "Bearer " + self.token,
                                   "Accept": "application/json",
                                   "Content-Type": "application/json",
                                   "User-Agent": "21percent-maximus"}, method="POST")
        try:
            with self.opener.open(request, timeout=60) as response:
                raw = response.read(4_000_001)
            require(len(raw) <= 4_000_000, "STAGE_WRITE_UNCERTAIN_READBACK_REQUIRED")
            data = json.loads(raw)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            # Status alone is safe; never read/print upstream error body.
            print("MAXIMUS_STAGE_HTTP_STATUS", code, flush=True)
            raise Refuse("STAGE_WRITE_UNCERTAIN_READBACK_REQUIRED") from None
        except (URLError, TimeoutError, ValueError):
            raise Refuse("STAGE_WRITE_UNCERTAIN_READBACK_REQUIRED") from None
        require(isinstance(data, dict) and data.get("success") is True
                and isinstance(data.get("result"), dict),
                "STAGE_WRITE_UNCERTAIN_READBACK_REQUIRED")
        return {"result": {"id": version_id(data["result"].get("id"))}}


def read_telegram_state(token, opener, *, registered_profile=False):
    require(isinstance(token, str) and TOKEN.fullmatch(token) is not None,
            "INVALID_TELEGRAM_CREDENTIALS")
    def call(method):
        require(method in ("getMe", "getWebhookInfo"), "READ_ONLY_METHOD_REQUIRED")
        req = Request("https://api.telegram.org/bot" + token + "/" + method,
                      data=b"{}", headers={"Content-Type": "application/json",
                      "User-Agent": "21percent-maximus"}, method="POST")
        try:
            with opener.open(req, timeout=15) as response:
                raw = response.read(262_145)
            require(len(raw) <= 262_144, "TELEGRAM_RESPONSE_TOO_LARGE")
            data = json.loads(raw)
        except (HTTPError, URLError, TimeoutError, ValueError):
            raise Refuse("TELEGRAM_READ_FAILED") from None
        require(isinstance(data, dict) and data.get("ok") is True
                and isinstance(data.get("result"), dict), "TELEGRAM_READ_FAILED")
        return data["result"]
    me = call("getMe")
    require(me.get("is_bot") is True and isinstance(me.get("username"), str)
            and me["username"].lower() == "maximusmd_bot", "TELEGRAM_IDENTITY_MISMATCH")
    info = call("getWebhookInfo")
    keys = ("url", "has_custom_certificate", "pending_update_count")
    if registered_profile:
        keys += ("max_connections", "allowed_updates", "last_error_date",
                 "last_synchronization_error_date")
    return {"identity": True, **{k: info.get(k) for k in keys}}


def telegram_absent(token, opener):
    verified_telegram_absent(read_telegram_state(token, opener))
    return True


def guarded_stage(read, create, recheck, check_telegram, token, secret,
                  *, digest=INITIAL_DIGEST, emit=lambda _: None, verify=verify_disabled):
    require(isinstance(token, str) and TOKEN.fullmatch(token) is not None
            and isinstance(secret, str) and SECRET.fullmatch(secret) is not None,
            "INVALID_TELEGRAM_CREDENTIALS")
    url = inspect_initial(read, digest=digest, emit=emit)
    require(verify(read, url) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    check_telegram()
    recheck()
    # Inventory again at the actual write boundary. Any unexpected version
    # (including a previous uncertain create) refuses further creation.
    def one_create(path, payload):
        initial_only_inventory(read)
        require(active_version(read) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
        check_telegram()
        recheck()
        return create(path, payload)
    result = stage_once(read, one_create, lambda: active_version(read), token, secret,
                        digest=digest)
    require(disabled_state(read) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("inspect", "stage"))
    parser.add_argument("--expected-sha", required=True)
    args = parser.parse_args()
    gate(args.expected_sha)
    verify_initial_source_context(args.expected_sha)
    cf = StagingCloudflare(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
                           os.environ.get("CLOUDFLARE_API_TOKEN", ""))
    def recheck():
        require(api("branches/main").get("commit", {}).get("sha") == args.expected_sha,
                "MAIN_MOVED")
    def emit(profile):
        print("MAXIMUS_STAGE_PROFILE", json.dumps(profile, sort_keys=True), flush=True)
    if args.operation == "inspect":
        inspect_initial(cf.read, emit=emit)
        recheck()
        print("MAXIMUS_STAGE_INSPECT_PASS", INITIAL_VERSION, INITIAL_DIGEST, flush=True)
        return
    token = os.environ.get("MAXIMUS_BOT_TOKEN", "")
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    target = guarded_stage(cf.read, cf.create_version, recheck,
                           lambda: telegram_absent(token, cf.opener), token, secret,
                           emit=emit)
    print("MAXIMUS_STAGED_VERSION_PASS", args.expected_sha, INITIAL_VERSION, target,
          INITIAL_DIGEST, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Refuse as exc:
        print("MAXIMUS_REFUSED", str(exc), flush=True)
        raise SystemExit(1) from None
    except Exception:
        print("MAXIMUS_STAGE_UNEXPECTED_ERROR_READBACK_REQUIRED", flush=True)
        raise SystemExit(1) from None
