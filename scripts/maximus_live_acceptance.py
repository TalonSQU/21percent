"""Read-only final first-cloud release acceptance. Owner attestations are explicit.
The successful exact owner run is consumed by repository maintenance.
"""
import argparse
import json
import os
import re
from datetime import datetime, timezone, timedelta
from maximus_deploy import Cloudflare, require, Refuse
from maximus_live_entry import admit, ACCEPT, STAGE, ACTIVATE, bundle_bytes
from maximus_live_activate import (successful_step, STAGE_STEP, ACTIVATE_STEP,
    staged_pair, verify_route, verify_probe)
from maximus_live_stage import CANDIDATE_DIGEST, require_registered
from maximus_cutover_provenance import verify_trial_deployment
from maximus_activation_transport import probe_enabled
from maximus_stage_transport import read_telegram_state
from maximus_activate import APPROVED_URL
from maximus_version_safety import version_id

OWNER_TEST = "NEW_START_HELP_FEED_MINIAPP_PC_OFF_PASS"
SCOPE = "APPROVE_FIRST_CLOUD_SCOPE"
PRIVACY = "OWNER_REVIEWED_PRIVACY_AND_CONTACT"
NETWORK = ("RF_NO_VPN_PASS", "RF_NO_VPN_NOT_VERIFIED")


def owner_acceptance(env):
    require(env.get("OWNER_TEST") == OWNER_TEST, "OWNER_REAL_TEST_REQUIRED")
    require(env.get("RELEASE_SCOPE") == SCOPE, "OWNER_SCOPE_APPROVAL_REQUIRED")
    require(env.get("PRIVACY_REVIEW") == PRIVACY, "OWNER_PRIVACY_REVIEW_REQUIRED")
    require(env.get("NETWORK_ACCEPTANCE") in NETWORK, "OWNER_NETWORK_STATUS_REQUIRED")
    return env["NETWORK_ACCEPTANCE"]


def accepted_live(read, telegram, probe, admission, target, deployment, data,
                  stage_window, activation_window, *, now=None):
    target, deployment = version_id(target), version_id(deployment)
    now = datetime.now(timezone.utc) if now is None else now
    require(stage_window[1] <= activation_window[0] <= activation_window[1]
            and now >= activation_window[1] + timedelta(seconds=300),
            "LIVE_PROPAGATION_OR_CHRONOLOGY_NOT_VERIFIED")
    def boundary():
        require(admission() is True, "LIVE_ADMISSION_REFUSED")
        namespace = staged_pair(read, target, data, stage_window)
        verify_route(read, namespace)
        require_registered(telegram())
        require(verify_trial_deployment(read, target, deployment,
                window=tuple(x.isoformat() for x in activation_window)) is True,
                "LIVE_DEPLOYMENT_CHANGED")
        return namespace
    previous = boundary()
    verify_probe(probe)
    require(boundary() == previous, "LIVE_NAMESPACE_CHANGED")
    return {"status": "LIVE_RELEASE_ACCEPTANCE_VERIFIED", "version": target,
            "deployment_id": deployment, "module_sha256": CANDIDATE_DIGEST,
            "webhook_unchanged": True, "namespace_verified": True,
            "write_attempted": False}


def run_id(env, key):
    value = env.get(key, "")
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value),
            "LIVE_RUN_ID_REQUIRED")
    return int(value)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    args = parser.parse_args()
    env = os.environ
    network = owner_acceptance(env)
    sha = env.get("EXPECTED_SHA", "")
    target, deployment = version_id(env.get("TARGET_VERSION", "")), version_id(env.get("DEPLOYMENT_ID", ""))
    def admission():
        return admit(env, ACCEPT)
    admission()
    stage_window = successful_step(sha, run_id(env, "STAGE_RUN_ID"), STAGE, "stage", STAGE_STEP)
    activation_window = successful_step(sha, run_id(env, "ACTIVATION_RUN_ID"),
                                        ACTIVATE, "activation", ACTIVATE_STEP)
    data = bundle_bytes(args.bundle_dir)
    cf = Cloudflare(env.get("CLOUDFLARE_ACCOUNT_ID", ""), env.get("CLOUDFLARE_API_TOKEN", ""))
    telegram = lambda: read_telegram_state(env.get("MAXIMUS_BOT_TOKEN", ""), cf.opener, registered_profile=True)
    probe = lambda: probe_enabled(APPROVED_URL, env.get("TELEGRAM_WEBHOOK_SECRET", ""))
    result = accepted_live(cf.read, telegram, probe, admission, target, deployment, data,
                           stage_window, activation_window)
    result.update(owner_real_test_attested=True, owner_scope_attested=True,
                  owner_privacy_review_attested=True, network_attestation=network,
                  live_event_forms_claimed=False, general_automatic_rollout_claimed=False)
    print("MAXIMUS_RELEASE_020_ACCEPTANCE", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("MAXIMUS_RELEASE_020_ACCEPTANCE_REFUSED", flush=True)
        raise SystemExit(1) from None
