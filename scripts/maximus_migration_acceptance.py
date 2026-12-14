"""Pure final U06 acceptance; no deployment or Telegram mutation interface.

Caller must independently verify actual successful U04/U05/U06 workflow
origins, owner approval, exact source/tag/CI and the retained target.
Attestations are explicit owner reports, not independently verified delivery.
"""
from datetime import datetime, timezone, timedelta
from maximus_deploy import require
from maximus_version_safety import version_id
from maximus_live_snapshot import ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_activate import verify_probe
from maximus_migration_activate import verified_snapshot
from maximus_migration_stage import MIGRATION_DIGEST
from maximus_stage_recovery import stamp


OWNER_TEST = "RESTORED_START_HELP_FEED_MINIAPP_PC_OFF_PASS"
NETWORK = ("RF_NO_VPN_PASS", "RF_NO_VPN_NOT_VERIFIED")


def accept_migration(read, telegram, probe, admit, target, accepted_bytes,
                     data, stage_window, activation_id, activation_window,
                     rollback_id, rollback_window, restoration_id,
                     restoration_window, *, owner_test, network, now=None,
                     provenance=reviewed_windows):
    require(owner_test == OWNER_TEST and network in NETWORK,
            "MIGRATION_ACCEPTANCE_OWNER_REQUIRED")
    target = version_id(target)
    ids = tuple(map(version_id, (activation_id, rollback_id, restoration_id)))
    require(len({ACCEPTED_DEPLOYMENT, *ids}) == 4,
            "MIGRATION_ACCEPTANCE_ORIGIN_REQUIRED")
    windows = (stage_window, activation_window, rollback_window, restoration_window)
    require(all(isinstance(window, (tuple, list)) and len(window) == 2
                for window in windows), "MIGRATION_ACCEPTANCE_TIME_REQUIRED")
    times = tuple(stamp(value) for window in windows for value in window)
    require(times == tuple(sorted(times)) and times[3] < times[4]
            and times[5] < times[6], "MIGRATION_ACCEPTANCE_TIME_REQUIRED")
    now = datetime.now(timezone.utc) if now is None else now
    require(isinstance(now, datetime) and now.utcoffset() is not None
            and now >= times[-1] + timedelta(seconds=300),
            "MIGRATION_ACCEPTANCE_PROPAGATION_WINDOW_REQUIRED")
    snapshot, _, staged_end = verified_snapshot(read, telegram, admit,
        target, accepted_bytes, data, stage_window, provenance)
    require(staged_end == times[1], "MIGRATION_ACCEPTANCE_STAGE_REQUIRED")
    window = tuple(value.isoformat() for value in times[-2:])
    before = snapshot(ids[-1], target, window)
    verify_probe(probe)
    require(snapshot(ids[-1], target, window) == before,
            "MIGRATION_ACCEPTANCE_STATE_CHANGED")
    return {"status": "MIGRATION_ACCEPTANCE_READBACK_VERIFIED",
            "version": target, "deployment_id": ids[-1],
            "module_sha256": MIGRATION_DIGEST, "namespace_verified": True,
            "webhook_profile_verified": True, "owner_real_test_attested": True,
            "owner_pc_off_attested": True, "network_attestation": network,
            "real_delivery_independently_verified": False,
            "global_propagation_verified": False, "storage_contents_verified": False,
            "storage_restored": False, "deployment_write_attempted": False}
