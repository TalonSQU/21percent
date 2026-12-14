"""U02 offline-testable read-only contract for the accepted enabled Worker.

Historical pins are from reviewed owner acceptance run 49080462297.
No CLI, credentials, mutation callbacks, deployment or Telegram registration.
A future protected caller must supply independently built accepted bytes and
verify exact trusted main/tag/CI and owner admission. A passing snapshot is
neither a database backup nor approval to upload or activate a new version.
"""
from datetime import timedelta

from maximus_deploy import require
from maximus_live_activate import successful_step, staged_pair, verify_route, STAGE_STEP, ACTIVATE_STEP
from maximus_live_entry import STAGE, ACTIVATE, ACCEPT
from maximus_live_stage import CANDIDATE_DIGEST, require_registered
from maximus_cutover_provenance import verify_trial_deployment
from maximus_version_safety import module_digest
from repository_maintenance import api

ACCEPTED_SHA = "f7ae11f0a916d169c7cacb85ae5fd2d8d8dcdfe7"
ACCEPTED_VERSION = "15502a1d-c7e8-4917-b1d0-9266d5f080a0"
ACCEPTED_DEPLOYMENT = "c2af6988-606d-4771-9543-e486609a341b"
STAGE_RUN = 49076628974
ACTIVATE_RUN = 49078588904
ACCEPT_RUN = 49080462297
ACCEPT_STEP = "Verify live update and owner acceptance"


def reviewed_windows(request=api):
    """Recheck exact historical owner-run metadata, not user-supplied UUIDs."""
    stage = successful_step(ACCEPTED_SHA, STAGE_RUN, STAGE, "stage", STAGE_STEP, request)
    active = successful_step(ACCEPTED_SHA, ACTIVATE_RUN, ACTIVATE, "activation", ACTIVATE_STEP, request)
    accepted = successful_step(ACCEPTED_SHA, ACCEPT_RUN, ACCEPT, "acceptance", ACCEPT_STEP, request)
    require(stage[0] <= stage[1] <= active[0] <= active[1] <= accepted[0] <= accepted[1]
            and accepted[1] >= active[1] + timedelta(seconds=300),
            "SNAPSHOT_HISTORY_CHRONOLOGY_INVALID")
    return stage, active


def read_accepted_snapshot(read, read_telegram, admission, accepted_bytes, *, provenance=reviewed_windows):
    """Inspect known 0.2.0 twice, bracketed by canonical deployment readback.

    Only injected read operations are accepted. Telegram getMe/getWebhookInfo
    are read-only methods even when transported by POST. No update is sent,
    pending queue size may legitimately change, and no secret values or raw
    API results leave this contract. The caller must enforce trusted transport.
    """
    require(admission() is True, "SNAPSHOT_ADMISSION_REFUSED")
    require(module_digest(accepted_bytes) == CANDIDATE_DIGEST, "SNAPSHOT_ACCEPTED_DIGEST_MISMATCH")
    stage, active = provenance()
    window = tuple(value.isoformat() for value in active)

    def deployment():
        require(verify_trial_deployment(read, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT,
                                        window=window) is True, "SNAPSHOT_DEPLOYMENT_CHANGED")

    def snapshot():
        namespace = staged_pair(read, ACCEPTED_VERSION, accepted_bytes, stage)
        verify_route(read, namespace)
        require_registered(read_telegram())
        return namespace

    deployment()
    namespace = snapshot()
    require(admission() is True, "SNAPSHOT_ADMISSION_REFUSED")
    require(snapshot() == namespace, "SNAPSHOT_NAMESPACE_CHANGED")
    deployment()
    require(admission() is True, "SNAPSHOT_ADMISSION_REFUSED")
    return {"status": "ACCEPTED_LIVE_SNAPSHOT_VERIFIED",
            "source_sha": ACCEPTED_SHA, "version": ACCEPTED_VERSION,
            "deployment_id": ACCEPTED_DEPLOYMENT, "module_sha256": CANDIDATE_DIGEST,
            "traffic_percent": 100, "namespace_verified": True,
            "webhook_profile_verified": True, "database_contents_verified": False,
            "real_delivery_verified": False, "write_attempted": False,
            "deployment_authorized": False}
