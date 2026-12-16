"""Owner-approved inactive content version upload. No activation or retry."""
import argparse
import json
import os

from maximus_deploy import Refuse
from maximus_event_admission import admission
from maximus_event_artifact import read_pair
from maximus_event_transport import EventStagingCloudflare
from maximus_event_stage import stage_event_once
from maximus_stage_transport import read_telegram_state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gate", action="store_true")
    mode.add_argument("--approved-gate", action="store_true")
    mode.add_argument("--artifact")
    args = parser.parse_args()
    boundary = admission(os.environ, approved=not args.gate)
    if args.gate or args.approved_gate:
        print("MAXIMUS_EVENT_STAGE_ADMISSION_PASS", flush=True)
        return
    old, new = read_pair(args.artifact)
    def telegram():
        return read_telegram_state(os.environ.get("MAXIMUS_STAGE_BOT_TOKEN", ""),
                                   cf.opener, registered_profile=True)
    cf = EventStagingCloudflare(os.environ.get("MAXIMUS_STAGE_ACCOUNT_ID", ""),
                              os.environ.get("MAXIMUS_STAGE_API_TOKEN", ""),
                              old, new, boundary, telegram)
    result = stage_event_once(cf.read, cf.create_version, telegram, boundary, old, new)
    result["verified_main_sha"] = os.environ["EXPECTED_SHA"]
    print("MAXIMUS_EVENT_STAGE_RESULT", json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("MAXIMUS_EVENT_STAGE_REFUSED", "REVIEW" if isinstance(exc, Refuse)
              and str(exc) == "EVENT_STAGE_REVIEW_REQUIRED" else "ADMISSION_OR_PREPARATION_FAILED",
              flush=True)
        raise SystemExit(1) from None
