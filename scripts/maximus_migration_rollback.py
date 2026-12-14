"""U05 pure enabled-to-enabled rollback contract.

No transport, CLI, credentials, lifecycle changes or automatic rollback.
Caller must verify successful U04 provenance, source/main/tag/CI and separate
owner approval; actual previous deployment guard and one POST are mandatory.
"""
from maximus_deploy import Refuse, require
from maximus_activate import DEPLOYMENTS, deployment_ack
from maximus_version_safety import version_id
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_stage import CANDIDATE_DIGEST
from maximus_live_activate import verify_probe
from maximus_migration_activate import verified_snapshot
from maximus_deployment_confirmation import latest_row, identity, confirm_deployment
from maximus_stage_recovery import stamp


def rollback_migration_once(read, create, telegram, probe, admit, target,
                            accepted_bytes, data, stage_window, activation_id,
                            activation_window, *, provenance=reviewed_windows):
    snapshot, active, end = verified_snapshot(read, telegram, admit, target,
        accepted_bytes, data, stage_window, provenance)
    activation_id = version_id(activation_id)
    require(activation_id != ACCEPTED_DEPLOYMENT
            and isinstance(activation_window, (list, tuple))
            and len(activation_window) == 2, "MIGRATION_ROLLBACK_ORIGIN_REQUIRED")
    start, finish = map(stamp, activation_window)
    require(end <= start <= finish, "MIGRATION_ROLLBACK_TIME_REQUIRED")
    window = (start.isoformat(), finish.isoformat())
    before = snapshot(activation_id, target, window)
    verify_probe(probe)
    require(snapshot(activation_id, target, window) == before,
            "MIGRATION_ROLLBACK_STATE_CHANGED")
    previous = identity(latest_row(read))
    require(previous[0] == activation_id and start <= previous[1] <= finish
            and admit() is True, "MIGRATION_ROLLBACK_PREVIOUS_CHANGED")
    try:
        # Never roll back to the original disabled version. Preserve the same
        # namespace and both code versions; do not restore or mutate SQLite.
        response = create(DEPLOYMENTS, {"strategy": "percentage",
            "versions": [{"version_id": ACCEPTED_VERSION, "percentage": 100}]})
        deployment = deployment_ack(response, ACCEPTED_VERSION)
        require(deployment != ACCEPTED_DEPLOYMENT
                and confirm_deployment(read, deployment, ACCEPTED_VERSION, previous) == deployment,
                "MIGRATION_ROLLBACK_ACK_REQUIRED")
        actual, created = identity(latest_row(read))
        require(actual == deployment and created > finish,
                "MIGRATION_ROLLBACK_DEPLOYMENT_TIME_REQUIRED")
        new_window = (created.isoformat(), created.isoformat())
        require(snapshot(deployment, ACCEPTED_VERSION, new_window) == before,
                "MIGRATION_ROLLBACK_STATE_CHANGED")
        verify_probe(probe)
        require(snapshot(deployment, ACCEPTED_VERSION, new_window) == before,
                "MIGRATION_ROLLBACK_STATE_CHANGED")
        return {"status": "MIGRATION_ROLLBACK_VERIFIED",
                "version": ACCEPTED_VERSION, "deployment_id": deployment,
                "previous_version": target, "module_sha256": CANDIDATE_DIGEST,
                "namespace_verified": True, "webhook_profile_verified": True,
                "real_delivery_verified": False, "global_propagation_verified": False,
                "storage_restored": False, "reactivation_authorized": False}
    except Exception:
        raise Refuse("MIGRATION_ROLLBACK_REVIEW_REQUIRED") from None
