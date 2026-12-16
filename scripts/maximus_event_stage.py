"""First post-migration content update: pure injected staging contract.

No CLI, credentials, HTTP transport, traffic change or retry. A future
protected caller must verify U06 acceptance, exact main/tag/CI and fresh
owner-approved source, exact final rebuild, serialized writes and approval.
The reviewed offline digest is not itself publication authorization.
"""
import base64

from maximus_deploy import Refuse, require
from maximus_activate import VERSIONS
from maximus_version_safety import version_id, module_digest
from maximus_stage import bindings_by_name, runtime_contract, exact_module
from maximus_live_stage import INHERITED, exact_inventory, require_registered
from maximus_live_activate import verify_route
from maximus_migration_stage import BASE_INVENTORY, MIGRATION_DIGEST, MIGRATION_BYTES
from maximus_migration_activation_entry import TARGET as RESTORED_VERSION, STAGE_WINDOW
from maximus_migration_acceptance_entry import RESTORATION_DEPLOYMENT, RESTORATION_WINDOW
from maximus_cutover_provenance import verify_trial_deployment
from maximus_stage_recovery import stamp

# Independently rebuilt twice in run 49547353154, then archive bytes checked.
EVENT_DIGEST = "55ee656040c497be5da80f24b94ddd766f51ccb66412cf909f6a91a6613c4352"
EVENT_BYTES = 49137
BASE_IDS = BASE_INVENTORY | {RESTORED_VERSION}


def check_bytes(old, new):
    require(len(old) == MIGRATION_BYTES and module_digest(old) == MIGRATION_DIGEST
            and len(new) == EVENT_BYTES and module_digest(new) == EVENT_DIGEST
            and old != new, "EVENT_STAGE_BYTES_MISMATCH")


def event_payload(active, old, new):
    check_bytes(old, new)
    module = exact_module(active, RESTORED_VERSION, MIGRATION_DIGEST)
    bindings_by_name(active, True)
    limits = runtime_contract(active, initial=False)
    require(not active.get("migrations"), "EVENT_STAGE_LIFECYCLE_FORBIDDEN")
    result = {"deploy": False, "main_module": module["name"],
              "modules": [{"name": module["name"], "content_type": module["content_type"],
                           "content_base64": base64.b64encode(new).decode("ascii")}],
              "compatibility_date": "2026-12-01", "compatibility_flags": [],
              "usage_model": "standard",
              "bindings": [{"name": name, "type": "inherit", "version_id": RESTORED_VERSION}
                           for name in INHERITED] +
                          [{"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"}]}
    if limits is not None:
        result["limits"] = limits.copy()
    return result


def verify_event_candidate(active, candidate, uid, old, new):
    uid = version_id(uid)
    require(uid not in BASE_IDS, "EVENT_STAGE_NOT_NEW")
    payload = event_payload(active, old, new)
    require(not candidate.get("migrations"), "EVENT_STAGE_LIFECYCLE_FORBIDDEN")
    require(bindings_by_name(candidate, True) == bindings_by_name(active, True)
            and runtime_contract(candidate, initial=False) == runtime_contract(active, initial=False),
            "EVENT_STAGE_RUNTIME_CHANGED")
    require(exact_module(candidate, uid, EVENT_DIGEST) == payload["modules"][0],
            "EVENT_STAGE_MODULE_CHANGED")
    return True


def stage_event_once(read, create, telegram, admit, old, new):
    """One injected inactive upload. On uncertainty stop; never retry.

    The caller's admission must establish the protected owner approval and
    independent U06/live provenance. No credentials enter this contract.
    """
    require(admit() is True, "EVENT_STAGE_ADMISSION_REQUIRED")
    check_bytes(old, new)

    def version(uid):
        value = read(VERSIONS + uid + "?include=modules").get("result")
        require(isinstance(value, dict) and value.get("id") == uid, "EVENT_STAGE_VERSION_REQUIRED")
        return value

    def deployment():
        require(verify_trial_deployment(read, RESTORED_VERSION, RESTORATION_DEPLOYMENT,
                                        window=RESTORATION_WINDOW) is True,
                "EVENT_STAGE_ACTIVE_CHANGED")

    def snapshot(ids):
        require(admit() is True, "EVENT_STAGE_ADMISSION_REQUIRED")
        deployment()
        exact_inventory(read, ids)
        active = version(RESTORED_VERSION)
        created = stamp(active.get("created_on"))
        require(stamp(STAGE_WINDOW[0]) <= created <= stamp(STAGE_WINDOW[1]),
                "EVENT_STAGE_ACTIVE_ORIGIN_CHANGED")
        namespace = bindings_by_name(active, True)
        payload = event_payload(active, old, new)
        verify_route(read, namespace)
        require_registered(telegram())
        exact_inventory(read, ids)
        deployment()
        require(admit() is True, "EVENT_STAGE_ADMISSION_REQUIRED")
        return (namespace, payload, created)

    before = snapshot(BASE_IDS)
    require(snapshot(BASE_IDS) == before, "EVENT_STAGE_STATE_CHANGED")
    try:
        # The real transport must also enforce the prior deployment and must
        # not retry any POST, even on a timeout or ambiguous acknowledgement.
        response = create(VERSIONS.rstrip("/"), before[1])
        require(isinstance(response, dict) and isinstance(response.get("result"), dict),
                "EVENT_STAGE_WRITE_UNCERTAIN")
        uid = version_id(response["result"].get("id"))
        require(uid not in BASE_IDS, "EVENT_STAGE_NOT_NEW")
        ids = BASE_IDS | {uid}

        def candidate():
            row = version(uid)
            verify_event_candidate(version(RESTORED_VERSION), row, uid, old, new)
            created = stamp(row.get("created_on"))
            rows = read(VERSIONS.rstrip("/") + "?page=1&per_page=20").get("result")
            matches = [item for item in rows if isinstance(item, dict) and item.get("id") == uid]
            require(len(matches) == 1 and created > stamp(RESTORATION_WINDOW[1])
                    and stamp(matches[0].get("created_on")) == created,
                    "EVENT_STAGE_CREATION_REQUIRED")
            return created

        first = candidate()
        require(snapshot(ids) == before and candidate() == first
                and snapshot(ids) == before, "EVENT_STAGE_STATE_CHANGED")
        return {"status": "EVENT_STAGE_VERIFIED", "version": uid,
                "previous_version": RESTORED_VERSION, "module_sha256": EVENT_DIGEST,
                "active_unchanged": True, "namespace_verified": True,
                "webhook_profile_verified": True, "deployment_authorized": False,
                "storage_contents_verified": False}
    except Exception:
        raise Refuse("EVENT_STAGE_REVIEW_REQUIRED") from None
