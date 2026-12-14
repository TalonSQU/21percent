"""U03 pure contract for the reviewed architecture-only migration.

No CLI, credentials, or network transport. The injected caller must verify
current exact main/tag/CI, source bridge, offline transition evidence, U02
provenance and separate owner approval; serialize writes. This module does
not authorize a deployment, read SQLite contents or guarantee propagation.
"""
import base64

from maximus_deploy import Refuse, require
from maximus_version_safety import INITIAL_VERSION, version_id, module_digest
from maximus_stage import bindings_by_name, runtime_contract, exact_module
from maximus_live_stage import PREVIOUS, CANDIDATE_DIGEST, INHERITED, exact_inventory, require_registered
from maximus_live_snapshot import ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT, reviewed_windows
from maximus_live_activate import staged_pair, verify_route
from maximus_cutover_provenance import verify_trial_deployment
from maximus_stage_recovery import stamp
from maximus_activate import VERSIONS

MIGRATION_DIGEST = "33d87ab13087e8eee0e4c18ecdc2289f7290f166aa4971036edd6086788f3366"
MIGRATION_BYTES = 48371
ACCEPTED_BYTES = 61947
BASE_INVENTORY = frozenset({INITIAL_VERSION, PREVIOUS, ACCEPTED_VERSION})


def migration_payload(accepted, data):
    require(len(data) == MIGRATION_BYTES and module_digest(data) == MIGRATION_DIGEST
            and MIGRATION_DIGEST != CANDIDATE_DIGEST, "MIGRATION_STAGE_DIGEST_MISMATCH")
    module = exact_module(accepted, ACCEPTED_VERSION, CANDIDATE_DIGEST)
    bindings_by_name(accepted, True)
    limits = runtime_contract(accepted, initial=False)
    require(not accepted.get("migrations"), "MIGRATION_STAGE_LIFECYCLE_FORBIDDEN")
    result = {"deploy": False, "main_module": module["name"],
              "modules": [{"name": module["name"], "content_type": module["content_type"],
                           "content_base64": base64.b64encode(data).decode("ascii")}],
              "compatibility_date": "2026-12-01", "compatibility_flags": [],
              "usage_model": "standard",
              "bindings": [{"name": name, "type": "inherit", "version_id": ACCEPTED_VERSION}
                           for name in INHERITED] +
                          [{"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"}]}
    if limits is not None:
        result["limits"] = limits.copy()
    return result


def verify_candidate(accepted, candidate, candidate_id, data):
    candidate_id = version_id(candidate_id)
    require(candidate_id not in BASE_INVENTORY, "MIGRATION_STAGE_NOT_NEW")
    payload = migration_payload(accepted, data)
    require(not candidate.get("migrations"), "MIGRATION_STAGE_LIFECYCLE_FORBIDDEN")
    require(bindings_by_name(accepted, True) == bindings_by_name(candidate, True),
            "MIGRATION_STAGE_NAMESPACE_CHANGED")
    require(runtime_contract(accepted, initial=False) == runtime_contract(candidate, initial=False),
            "MIGRATION_STAGE_RUNTIME_CHANGED")
    require(exact_module(candidate, candidate_id, MIGRATION_DIGEST) == payload["modules"][0],
            "MIGRATION_STAGE_MODULE_CHANGED")
    return True


def stage_migration_once(read, create, telegram, admit, accepted_bytes, data, *,
                         provenance=reviewed_windows):
    """One injected POST only; uncertainty requires separate recovery."""
    require(admit() is True, "MIGRATION_STAGE_ADMISSION_REFUSED")
    require(len(accepted_bytes) == ACCEPTED_BYTES and module_digest(accepted_bytes) == CANDIDATE_DIGEST,
            "MIGRATION_STAGE_ACCEPTED_DIGEST_MISMATCH")
    require(len(data) == MIGRATION_BYTES and module_digest(data) == MIGRATION_DIGEST,
            "MIGRATION_STAGE_DIGEST_MISMATCH")
    stage, active = provenance()
    window = tuple(value.isoformat() for value in active)
    def deployment():
        require(verify_trial_deployment(read, ACCEPTED_VERSION, ACCEPTED_DEPLOYMENT,
                                        window=window) is True, "MIGRATION_STAGE_ACTIVE_CHANGED")
    def version(uid):
        value = read(VERSIONS + uid + "?include=modules").get("result")
        require(isinstance(value, dict), "MIGRATION_STAGE_METADATA_REQUIRED")
        return value

    deployment()
    namespace = staged_pair(read, ACCEPTED_VERSION, accepted_bytes, stage)
    accepted = version(ACCEPTED_VERSION)
    payload = migration_payload(accepted, data)
    require(bindings_by_name(accepted, True) == namespace, "MIGRATION_STAGE_NAMESPACE_CHANGED")

    def boundary(expected):
        require(admit() is True, "MIGRATION_STAGE_ADMISSION_REFUSED")
        exact_inventory(read, expected)
        current = version(ACCEPTED_VERSION)
        require(bindings_by_name(current, True) == namespace
                and migration_payload(current, data) == payload,
                "MIGRATION_STAGE_ACCEPTED_CHANGED")
        verify_route(read, namespace)
        require_registered(telegram())
        deployment()
        exact_inventory(read, expected)

    boundary(BASE_INVENTORY)
    try:
        # Never retry this callback. The real caller must forbid transport retries.
        response = create(VERSIONS.rstrip("/"), payload)
        require(isinstance(response, dict) and isinstance(response.get("result"), dict),
                "MIGRATION_STAGE_WRITE_UNCERTAIN")
        uid = version_id(response["result"].get("id"))
        require(uid not in BASE_INVENTORY, "MIGRATION_STAGE_NOT_NEW")
        expected = BASE_INVENTORY | {uid}
        def candidate():
            row = version(uid)
            verify_candidate(accepted, row, uid, data)
            created = stamp(row.get("created_on"))
            rows = read(VERSIONS.rstrip("/") + "?page=1&per_page=20").get("result")
            matches = [item for item in rows if isinstance(item, dict) and item.get("id") == uid]
            require(len(matches) == 1 and created > active[1]
                    and stamp(matches[0].get("created_on")) == created,
                    "MIGRATION_STAGE_CREATION_NOT_VERIFIED")
            return created
        first = candidate()
        boundary(expected)
        require(candidate() == first, "MIGRATION_STAGE_CREATION_CHANGED")
        boundary(expected)
        require(admit() is True, "MIGRATION_STAGE_ADMISSION_REFUSED")
        return {"status": "MIGRATION_STAGE_VERIFIED", "version": uid,
                "previous_version": ACCEPTED_VERSION, "module_sha256": MIGRATION_DIGEST,
                "active_unchanged": True, "webhook_profile_verified": True,
                "namespace_verified": True, "deployment_authorized": False}
    except Exception:
        raise Refuse("MIGRATION_STAGE_REVIEW_REQUIRED") from None
