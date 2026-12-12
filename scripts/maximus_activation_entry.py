"""Protected initial MAXIMUS activation entrypoint. No Telegram mutation."""
import argparse
import json
import os

from maximus_deploy import require, Refuse, gate, preflight, active_version
from maximus_version_safety import INITIAL_VERSION, version_id, verify_initial_source_context
from maximus_stage import INITIAL_DIGEST, SECRET
from maximus_stage_transport import read_telegram_state, VERSIONS as VERSION_LIST
from maximus_activate import APPROVED_URL, activate_once, read_pair, verified_telegram_absent
from maximus_activation_transport import ActivationCloudflare, verify_enabled_state
from maximus_recovered_provenance import verify_activation_provenance
from maximus_stage_recovery import version_disabled_state as disabled_state, verify_exact_disabled as verify_disabled
from repository_maintenance import api


def exact_inventory(read, target):
    data = read(VERSION_LIST + "?page=1&per_page=20")
    rows, info = data.get("result"), data.get("result_info")
    require(isinstance(rows, list) and len(rows) == 2 and isinstance(info, dict)
            and info.get("page") == 1 and info.get("total_count") == 2
            and all(isinstance(row, dict) for row in rows)
            and {row.get("id") for row in rows} == {INITIAL_VERSION, target},
            "UNEXPECTED_VERSION_INVENTORY")


def check_staged(read, target, *, digest=INITIAL_DIGEST, verify=verify_disabled):
    exists, url = preflight(read)
    require(exists and url + "/telegram" == APPROVED_URL, "APPROVED_WORKER_REQUIRED")
    require(disabled_state(read, digest=digest) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    exact_inventory(read, target)
    read_pair(read, target, digest)
    require(verify(read, url, digest=digest) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
    return True


def guarded_activate(read, create, telegram, recheck, target, secret, *,
                     digest=INITIAL_DIGEST, check=check_staged,
                     verify=verify_enabled_state):
    require(isinstance(secret, str) and SECRET.fullmatch(secret) is not None,
            "INVALID_WEBHOOK_SECRET")
    check(read, target, digest=digest)
    verified_telegram_absent(telegram())
    recheck()

    def write(path, payload):
        # Final independent checks immediately before the only write.
        exact_inventory(read, target)
        require(disabled_state(read, digest=digest) == INITIAL_VERSION, "ACTIVE_VERSION_CHANGED")
        verified_telegram_absent(telegram())
        recheck()
        return create(path, payload)

    def probe(url):
        require(url == APPROVED_URL, "APPROVED_WORKER_REQUIRED")
        evidence = verify(read, target, secret, digest=digest)
        return {"unauthorized": evidence["unauthorized_status"],
                "authenticated_invalid": evidence["authenticated_invalid_status"],
                "exact_body_no_store": True}

    return activate_once(read, write, telegram, probe, target, digest=digest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("inspect-staged", "activate", "verify-active", "rollback-before-webhook"))
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--target-version", required=True)
    args = parser.parse_args()
    gate(args.expected_sha)
    verify_initial_source_context(args.expected_sha)
    target = version_id(args.target_version)
    evidence = verify_activation_provenance(target, args.expected_sha)
    require(evidence["target"] == target, "STAGING_EVIDENCE_MISMATCH")
    cf = ActivationCloudflare(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
                              os.environ.get("CLOUDFLARE_API_TOKEN", ""), target)

    def recheck():
        require(api("branches/main").get("commit", {}).get("sha") == args.expected_sha,
                "MAIN_MOVED")

    if args.operation == "inspect-staged":
        check_staged(cf.read, target)
        recheck()
        print("MAXIMUS_STAGED_INSPECT_PASS", target, INITIAL_DIGEST, flush=True)
        return

    if args.operation == "rollback-before-webhook":
        from maximus_rollback import guarded_rollback
        from maximus_activation_transport import RollbackCloudflare
        rollback_cf = RollbackCloudflare(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""),
                                         os.environ.get("CLOUDFLARE_API_TOKEN", ""))
        token = os.environ.get("MAXIMUS_BOT_TOKEN", "")
        result = guarded_rollback(rollback_cf.read, rollback_cf.create_deployment,
                                  lambda: read_telegram_state(token, rollback_cf.opener),
                                  recheck, target, args.expected_sha)
        print("MAXIMUS_ROLLBACK_RESULT", json.dumps(result, sort_keys=True), flush=True)
        require(result["status"] == "ROLLED_BACK", "ROLLBACK_REVIEW_REQUIRED")
        return

    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    if args.operation == "verify-active":
        evidence = verify_enabled_state(cf.read, target, secret)
        recheck()
        print("MAXIMUS_ACTIVE_READBACK", json.dumps(evidence, sort_keys=True), flush=True)
        return

    token = os.environ.get("MAXIMUS_BOT_TOKEN", "")
    result = guarded_activate(cf.read, cf.create_deployment,
                              lambda: read_telegram_state(token, cf.opener),
                              recheck, target, secret)
    recheck()
    print("MAXIMUS_ACTIVATION_RESULT", json.dumps(result, sort_keys=True), flush=True)
    require(result["status"] == "ACTIVE", "ACTIVATION_REVIEW_REQUIRED")


if __name__ == "__main__":
    try:
        main()
    except Refuse as exc:
        print("MAXIMUS_REFUSED", str(exc), flush=True)
        raise SystemExit(1) from None
    except Exception:
        print("MAXIMUS_ACTIVATION_UNEXPECTED_ERROR_READBACK_REQUIRED", flush=True)
        raise SystemExit(1) from None
