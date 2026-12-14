"""Read-only evidence after an uncertain architecture migration upload.

No transport, CLI, credentials, retry, or approval of activation. A future
protected caller must verify the exact failed owner run and its stage step
window and independently reproduce the accepted and migration bytes.
"""
from maximus_deploy import require
from maximus_version_safety import INITIAL_VERSION, version_id, module_digest
from maximus_stage import INITIAL_DIGEST, verify_staged, bindings_by_name
from maximus_live_stage import PREVIOUS, CANDIDATE_DIGEST, verify_live_version, require_registered
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_activate import verify_route
from maximus_migration_stage import (BASE_INVENTORY, MIGRATION_DIGEST, MIGRATION_BYTES,
    ACCEPTED_BYTES, migration_payload, verify_candidate)
from maximus_stage_recovery import stamp
from maximus_cutover_provenance import verify_trial_deployment
from maximus_activate import VERSIONS


def inventory(read):
    response = read(VERSIONS.rstrip("/") + "?page=1&per_page=20")
    rows, info = response.get("result"), response.get("result_info")
    require(isinstance(rows, list) and isinstance(info, dict)
            and info.get("page") == 1 and type(info.get("total_count")) is int
            and info["total_count"] == len(rows) and len(rows) in (3, 4)
            and all(isinstance(row, dict) for row in rows), "MIGRATION_RECOVERY_INVENTORY_REQUIRED")
    values = {version_id(row.get("id")): stamp(row.get("created_on")) for row in rows}
    require(len(values) == len(rows) and BASE_INVENTORY <= values.keys(),
            "MIGRATION_RECOVERY_INVENTORY_REQUIRED")
    return values


def recover_migration(read, telegram, admit, accepted_bytes, data, failed_window, *,
                      provenance=reviewed_windows):
    require(admit() is True, "MIGRATION_RECOVERY_ADMISSION_REQUIRED")
    require(len(accepted_bytes) == ACCEPTED_BYTES and module_digest(accepted_bytes) == CANDIDATE_DIGEST
            and len(data) == MIGRATION_BYTES and module_digest(data) == MIGRATION_DIGEST,
            "MIGRATION_RECOVERY_DIGEST_REQUIRED")
    require(isinstance(failed_window, (list, tuple)) and len(failed_window) == 2,
            "MIGRATION_RECOVERY_WINDOW_REQUIRED")
    start, end = map(stamp, failed_window)
    staged, active = provenance()
    require(active[1] < start <= end, "MIGRATION_RECOVERY_WINDOW_REQUIRED")
    window = tuple(value.isoformat() for value in active)

    def deployment():
        require(verify_trial_deployment(read, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT,
                                        window=window) is True, "MIGRATION_RECOVERY_TRAFFIC_CHANGED")

    def version(uid):
        value = read(VERSIONS + uid + "?include=modules").get("result")
        require(isinstance(value, dict) and value.get("id") == uid,
                "MIGRATION_RECOVERY_METADATA_REQUIRED")
        return value

    def snapshot():
        require(admit() is True, "MIGRATION_RECOVERY_ADMISSION_REQUIRED")
        deployment()
        observed = inventory(read)
        initial, previous, accepted = map(version, (INITIAL_VERSION, PREVIOUS, ACCEPTED_VERSION))
        verify_staged(initial, previous, PREVIOUS, digest=INITIAL_DIGEST)
        verify_live_version(previous, accepted, ACCEPTED_VERSION, accepted_bytes, digest=CANDIDATE_DIGEST)
        require(staged[0] <= observed[ACCEPTED_VERSION] <= staged[1]
                and stamp(accepted.get("created_on")) == observed[ACCEPTED_VERSION],
                "MIGRATION_RECOVERY_ACCEPTED_TIME_REQUIRED")
        migration_payload(accepted, data)
        namespace = bindings_by_name(accepted, True)
        extra = set(observed) - BASE_INVENTORY
        target = next(iter(extra)) if extra else None
        if target:
            created = observed[target]
            require(start <= created <= end, "MIGRATION_RECOVERY_TARGET_TIME_REQUIRED")
            candidate = version(target)
            require(stamp(candidate.get("created_on")) == created,
                    "MIGRATION_RECOVERY_TARGET_TIME_REQUIRED")
            verify_candidate(accepted, candidate, target, data)
        verify_route(read, namespace)
        require_registered(telegram())
        deployment()
        require(inventory(read) == observed, "MIGRATION_RECOVERY_INVENTORY_CHANGED")
        return observed, namespace, target

    first = snapshot()
    require(snapshot() == first and admit() is True, "MIGRATION_RECOVERY_CHANGED")
    target = first[2]
    return {"status": "STAGED_VERSION_OBSERVED" if target else "NO_NEW_VERSION_OBSERVED",
            "version": target, "previous_version": ACCEPTED_VERSION,
            "active_unchanged": True, "namespace_verified": True,
            "webhook_profile_verified": True, "write_acknowledgement_verified": False,
            "retry_authorized": False, "deployment_authorized": False}
