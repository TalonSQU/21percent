"""U04 pure activation contract. No CLI, transport, credentials or retries.

Caller must independently verify exact successful protected U03 provenance,
source/tag/CI, owner approval, serialization and previous-deployment POST guard.
This contract does not establish real delivery or global code propagation.
"""
from maximus_deploy import Refuse, require
from maximus_activate import DEPLOYMENTS, VERSIONS, deployment_ack
from maximus_version_safety import INITIAL_VERSION, version_id, module_digest
from maximus_stage import INITIAL_DIGEST, verify_staged, bindings_by_name
from maximus_live_stage import PREVIOUS, CANDIDATE_DIGEST, verify_live_version, require_registered
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_activate import verify_route, verify_probe
from maximus_migration_stage import (BASE_INVENTORY, ACCEPTED_BYTES, MIGRATION_BYTES,
    MIGRATION_DIGEST, verify_candidate)
from maximus_migration_recovery import inventory
from maximus_cutover_provenance import verify_trial_deployment
from maximus_deployment_confirmation import latest_row, identity, confirm_deployment
from maximus_stage_recovery import stamp


def verified_snapshot(read, telegram, admit, target, accepted_bytes, data,
                      stage_window, provenance):
    """Build the shared read-only four-version and namespace verifier."""
    require(admit() is True, "MIGRATION_ACTIVATION_ADMISSION_REQUIRED")
    target = version_id(target)
    require(target not in BASE_INVENTORY, "MIGRATION_ACTIVATION_TARGET_REQUIRED")
    require(len(accepted_bytes) == ACCEPTED_BYTES and module_digest(accepted_bytes) == CANDIDATE_DIGEST
            and len(data) == MIGRATION_BYTES and module_digest(data) == MIGRATION_DIGEST,
            "MIGRATION_ACTIVATION_DIGEST_REQUIRED")
    require(isinstance(stage_window, (list, tuple)) and len(stage_window) == 2,
            "MIGRATION_ACTIVATION_WINDOW_REQUIRED")
    start, end = map(stamp, stage_window)
    staged, active = provenance()
    require(active[1] < start <= end, "MIGRATION_ACTIVATION_WINDOW_REQUIRED")

    def version(uid):
        value = read(VERSIONS + uid + "?include=modules").get("result")
        require(isinstance(value, dict) and value.get("id") == uid,
                "MIGRATION_ACTIVATION_VERSION_REQUIRED")
        return value

    def snapshot(deployment, uid, window):
        require(admit() is True, "MIGRATION_ACTIVATION_ADMISSION_REQUIRED")
        require(verify_trial_deployment(read, uid, deployment, window=window) is True,
                "MIGRATION_ACTIVATION_TRAFFIC_REQUIRED")
        observed = inventory(read)
        require(set(observed) == BASE_INVENTORY | {target}, "MIGRATION_ACTIVATION_INVENTORY_REQUIRED")
        initial, previous, accepted, candidate = map(version, (INITIAL_VERSION, PREVIOUS, ACCEPTED_VERSION, target))
        verify_staged(initial, previous, PREVIOUS, digest=INITIAL_DIGEST)
        verify_live_version(previous, accepted, ACCEPTED_VERSION, accepted_bytes, digest=CANDIDATE_DIGEST)
        require(staged[0] <= observed[ACCEPTED_VERSION] <= staged[1]
                and stamp(accepted.get("created_on")) == observed[ACCEPTED_VERSION]
                and start <= observed[target] <= end
                and stamp(candidate.get("created_on")) == observed[target],
                "MIGRATION_ACTIVATION_CREATION_REQUIRED")
        require(verify_candidate(accepted, candidate, target, data) is True,
                "MIGRATION_ACTIVATION_CANDIDATE_REQUIRED")
        namespace = bindings_by_name(accepted, True)
        verify_route(read, namespace)
        require_registered(telegram())
        require(inventory(read) == observed
                and verify_trial_deployment(read, uid, deployment, window=window) is True
                and admit() is True, "MIGRATION_ACTIVATION_STATE_CHANGED")
        return observed, namespace

    return snapshot, active, end


def activate_migration_once(read, create, telegram, probe, admit, target,
                            accepted_bytes, data, stage_window, *, provenance=reviewed_windows):
    snapshot, active, end = verified_snapshot(read, telegram, admit, target,
        accepted_bytes, data, stage_window, provenance)
    old_window = tuple(value.isoformat() for value in active)
    before = snapshot(ACCEPTED_DEPLOYMENT, ACCEPTED_VERSION, old_window)
    verify_probe(probe)
    require(snapshot(ACCEPTED_DEPLOYMENT, ACCEPTED_VERSION, old_window) == before,
            "MIGRATION_ACTIVATION_STATE_CHANGED")
    previous = identity(latest_row(read))
    require(previous[0] == ACCEPTED_DEPLOYMENT and active[0] <= previous[1] <= active[1]
            and admit() is True, "MIGRATION_ACTIVATION_PREVIOUS_CHANGED")
    try:
        # The real transport must independently enforce the previous ID and UUID
        # immediately before the single POST, and must never retry.
        response = create(DEPLOYMENTS, {"strategy": "percentage",
                                       "versions": [{"version_id": target, "percentage": 100}]})
        deployment = deployment_ack(response, target)
        require(confirm_deployment(read, deployment, target, previous) == deployment,
                "MIGRATION_ACTIVATION_ACK_REQUIRED")
        actual, created = identity(latest_row(read))
        require(actual == deployment and created > end,
                "MIGRATION_ACTIVATION_DEPLOYMENT_TIME_REQUIRED")
        new_window = (created.isoformat(), created.isoformat())
        require(snapshot(deployment, target, new_window) == before,
                "MIGRATION_ACTIVATION_STATE_CHANGED")
        verify_probe(probe)
        require(snapshot(deployment, target, new_window) == before,
                "MIGRATION_ACTIVATION_STATE_CHANGED")
        return {"status": "MIGRATION_ACTIVE_VERIFIED", "version": target,
                "deployment_id": deployment, "previous_version": ACCEPTED_VERSION,
                "module_sha256": MIGRATION_DIGEST, "namespace_verified": True,
                "webhook_profile_verified": True, "real_delivery_verified": False,
                "global_propagation_verified": False, "rollback_authorized": False}
    except Exception:
        raise Refuse("MIGRATION_ACTIVATION_REVIEW_REQUIRED") from None
