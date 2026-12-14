"""U06 pure restoration contract after verified enabled-to-enabled rollback.

No CLI, credentials, external transport, automatic restoration or retries.
Protected caller must pin actual successful U04/U05 evidence, owner testing
and separate owner approval, and guard the exact previous deployment at POST.
"""
from maximus_deploy import Refuse, require
from maximus_activate import DEPLOYMENTS, deployment_ack
from maximus_version_safety import version_id
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_activate import verify_probe
from maximus_migration_stage import MIGRATION_DIGEST
from maximus_migration_activate import verified_snapshot
from maximus_deployment_confirmation import latest_row, identity, confirm_deployment
from maximus_stage_recovery import stamp


def restore_migration_once(read, create, telegram, probe, admit, target,
                           accepted_bytes, data, stage_window, activation_id,
                           activation_window, rollback_id, rollback_window,
                           *, provenance=reviewed_windows):
    snapshot, _, staged_end = verified_snapshot(read, telegram, admit, target,
        accepted_bytes, data, stage_window, provenance)
    activation_id, rollback_id = map(version_id, (activation_id, rollback_id))
    require(len({ACCEPTED_DEPLOYMENT, activation_id, rollback_id}) == 3
            and all(isinstance(window, (list, tuple)) and len(window) == 2
                    for window in (activation_window, rollback_window)),
            "MIGRATION_RESTORE_ORIGIN_REQUIRED")
    activated_start, activated_end = map(stamp, activation_window)
    start, finish = map(stamp, rollback_window)
    require(staged_end <= activated_start <= activated_end < start <= finish,
            "MIGRATION_RESTORE_TIME_REQUIRED")
    window = (start.isoformat(), finish.isoformat())
    before = snapshot(rollback_id, ACCEPTED_VERSION, window)
    verify_probe(probe)
    require(snapshot(rollback_id, ACCEPTED_VERSION, window) == before,
            "MIGRATION_RESTORE_STATE_CHANGED")
    previous = identity(latest_row(read))
    require(previous[0] == rollback_id and start <= previous[1] <= finish
            and admit() is True, "MIGRATION_RESTORE_PREVIOUS_CHANGED")
    try:
        response = create(DEPLOYMENTS, {"strategy": "percentage",
            "versions": [{"version_id": target, "percentage": 100}]})
        deployment = deployment_ack(response, target)
        require(deployment not in {ACCEPTED_DEPLOYMENT, activation_id, rollback_id}
                and confirm_deployment(read, deployment, target, previous) == deployment,
                "MIGRATION_RESTORE_ACK_REQUIRED")
        actual, created = identity(latest_row(read))
        require(actual == deployment and created > finish,
                "MIGRATION_RESTORE_DEPLOYMENT_TIME_REQUIRED")
        new_window = (created.isoformat(), created.isoformat())
        require(snapshot(deployment, target, new_window) == before,
                "MIGRATION_RESTORE_STATE_CHANGED")
        verify_probe(probe)
        require(snapshot(deployment, target, new_window) == before,
                "MIGRATION_RESTORE_STATE_CHANGED")
        return {"status": "MIGRATION_RESTORE_VERIFIED",
                "version": target, "deployment_id": deployment,
                "previous_version": ACCEPTED_VERSION, "module_sha256": MIGRATION_DIGEST,
                "namespace_verified": True, "webhook_profile_verified": True,
                "real_delivery_verified": False, "global_propagation_verified": False,
                "storage_restored": False, "final_acceptance_verified": False}
    except Exception:
        raise Refuse("MIGRATION_RESTORE_REVIEW_REQUIRED") from None
