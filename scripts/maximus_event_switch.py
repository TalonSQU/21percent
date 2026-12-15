"""Pure first content-update activation and separately admitted rollback.

No CLI, credentials, HTTP transport, automatic rollback or retries.
Caller must independently verify U06, exact final main/tag/CI and rebuild,
actual protected stage/activation origin and owner approval; serialize writes
and enforce the expected previous deployment in the transport before POST.
"""
from maximus_deploy import Refuse, require
from maximus_activate import DEPLOYMENTS, VERSIONS, deployment_ack
from maximus_version_safety import version_id, module_digest
from maximus_stage import bindings_by_name
from maximus_live_stage import exact_inventory, require_registered
from maximus_live_activate import verify_route, verify_probe
from maximus_event_stage import (BASE_IDS, RESTORED_VERSION, RESTORATION_DEPLOYMENT,
    RESTORATION_WINDOW, STAGE_WINDOW, check_bytes, verify_event_candidate)
from maximus_cutover_provenance import verify_trial_deployment
from maximus_deployment_confirmation import latest_row, identity, exact_traffic, confirm_deployment
from maximus_stage_recovery import stamp


def interval(window):
    require(isinstance(window, (tuple, list)) and len(window) == 2,
            "EVENT_SWITCH_WINDOW_REQUIRED")
    start, end = map(stamp, window)
    require(start <= end, "EVENT_SWITCH_WINDOW_REQUIRED")
    return start, end


def verified_pair(read, telegram, admit, target, old, new, stage_window):
    require(admit() is True, "EVENT_SWITCH_ADMISSION_REQUIRED")
    target = version_id(target)
    require(target not in BASE_IDS, "EVENT_SWITCH_TARGET_REQUIRED")
    check_bytes(old, new)
    start, end = interval(stage_window)
    require(stamp(RESTORATION_WINDOW[1]) < start, "EVENT_SWITCH_WINDOW_REQUIRED")
    ids = BASE_IDS | {target}

    def version(uid):
        row = read(VERSIONS + uid + "?include=modules").get("result")
        require(isinstance(row, dict) and row.get("id") == uid, "EVENT_SWITCH_VERSION_REQUIRED")
        return row

    def snapshot(deployment, uid, window):
        require(admit() is True, "EVENT_SWITCH_ADMISSION_REQUIRED")
        require(verify_trial_deployment(read, uid, deployment, window=window) is True,
                "EVENT_SWITCH_TRAFFIC_REQUIRED")
        exact_inventory(read, ids)
        active, candidate = version(RESTORED_VERSION), version(target)
        require(verify_event_candidate(active, candidate, target, old, new) is True,
                "EVENT_SWITCH_PAIR_REQUIRED")
        old_time, new_time = stamp(active.get("created_on")), stamp(candidate.get("created_on"))
        require(stamp(STAGE_WINDOW[0]) <= old_time <= stamp(STAGE_WINDOW[1])
                and start <= new_time <= end, "EVENT_SWITCH_CREATION_REQUIRED")
        rows = read(VERSIONS.rstrip("/") + "?page=1&per_page=20").get("result")
        require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
                "EVENT_SWITCH_INVENTORY_REQUIRED")
        observed = {version_id(row.get("id")): stamp(row.get("created_on")) for row in rows}
        require(len(observed) == len(rows) == len(ids) and set(observed) == ids
                and observed[RESTORED_VERSION] == old_time and observed[target] == new_time,
                "EVENT_SWITCH_INVENTORY_REQUIRED")
        namespace = bindings_by_name(active, True)
        verify_route(read, namespace)
        require_registered(telegram())
        exact_inventory(read, ids)
        require(verify_trial_deployment(read, uid, deployment, window=window) is True
                and admit() is True, "EVENT_SWITCH_STATE_CHANGED")
        return observed, namespace

    return snapshot, end


def _switch(read, create, probe, admit, snapshot, previous_id, previous_version,
            previous_window, target, after_time, data, status, forbidden):
    start, end = interval(previous_window)
    before = snapshot(previous_id, previous_version, previous_window)
    verify_probe(probe)
    require(snapshot(previous_id, previous_version, previous_window) == before,
            "EVENT_SWITCH_STATE_CHANGED")
    row = latest_row(read)
    previous = identity(row)
    exact_traffic(row, previous_version)
    require(previous[0] == previous_id and start <= previous[1] <= end
            and admit() is True, "EVENT_SWITCH_PREVIOUS_CHANGED")
    try:
        # Exactly one injected POST. Never replay a possibly committed write.
        response = create(DEPLOYMENTS, {"strategy": "percentage",
            "versions": [{"version_id": target, "percentage": 100}]})
        deployment = deployment_ack(response, target)
        require(deployment not in forbidden
                and confirm_deployment(read, deployment, target, previous) == deployment,
                "EVENT_SWITCH_ACK_REQUIRED")
        actual, created = identity(latest_row(read))
        require(actual == deployment and created > after_time and created > end,
                "EVENT_SWITCH_TIME_REQUIRED")
        window = (created.isoformat(), created.isoformat())
        require(snapshot(deployment, target, window) == before, "EVENT_SWITCH_STATE_CHANGED")
        verify_probe(probe)
        require(snapshot(deployment, target, window) == before, "EVENT_SWITCH_STATE_CHANGED")
        return {"status": status, "version": target, "deployment_id": deployment,
                "previous_version": previous_version, "module_sha256": module_digest(data),
                "namespace_verified": True, "webhook_profile_verified": True,
                "real_delivery_verified": False, "global_propagation_verified": False,
                "storage_contents_verified": False, "storage_restored": False,
                "next_write_authorized": False}
    except Exception:
        raise Refuse("EVENT_SWITCH_REVIEW_REQUIRED") from None


def activate_event_once(read, create, telegram, probe, admit, target, old, new, stage_window):
    snapshot, end = verified_pair(read, telegram, admit, target, old, new, stage_window)
    return _switch(read, create, probe, admit, snapshot, RESTORATION_DEPLOYMENT,
                   RESTORED_VERSION, RESTORATION_WINDOW, target, end, new,
                   "EVENT_ACTIVE_VERIFIED", {RESTORATION_DEPLOYMENT})


def rollback_event_once(read, create, telegram, probe, admit, target, old, new,
                        stage_window, activation_id, activation_window):
    # Caller must independently prove the successful activation and a separate
    # rollback approval. Never use a disabled version or replay the old stage.
    snapshot, stage_end = verified_pair(read, telegram, admit, target, old, new, stage_window)
    activation_id = version_id(activation_id)
    start, end = interval(activation_window)
    require(activation_id != RESTORATION_DEPLOYMENT and stage_end <= start,
            "EVENT_ROLLBACK_ORIGIN_REQUIRED")
    return _switch(read, create, probe, admit, snapshot, activation_id, target,
                   activation_window, RESTORED_VERSION, end, old, "EVENT_ROLLBACK_VERIFIED",
                   {RESTORATION_DEPLOYMENT, activation_id})
