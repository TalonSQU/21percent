"""First enabled-to-enabled update, pure injected contract. No production CLI.

Admission, trusted exact bundle/source, serialization and recovery evidence are
separate. Never repeat a possibly committed POST. No Telegram mutation.
"""
import base64
import hashlib
from maximus_deploy import WORKER, Refuse, require
from maximus_version_safety import INITIAL_VERSION, version_id, module_digest
from maximus_stage import INITIAL_DIGEST, bindings_by_name, runtime_contract, exact_module, verify_staged
from maximus_cutover_provenance import verify_trial_deployment
from maximus_activate import VERSIONS, APPROVED_URL

PREVIOUS = "2362c7f6-3841-4282-8596-e157ed51a508"
PREVIOUS_DEPLOYMENT = "caa18ae1-18ae-4336-b46a-79b1aba2297d"
PREVIOUS_WINDOW = ("2026-12-12T19:07:25Z", "2026-12-12T19:07:52Z")
# Offline exact candidate evidence, not proof of any uploaded/deployed version.
CANDIDATE_DIGEST = "b1dc907289a86e99d3b366801426d327a9fe8e5c144131e8cf5e6cd697f49d06"
CANDIDATE_SOURCE = "d75005a9d7124579a621e4f3a56041863629f3b1"
INHERITED = ("DELIVERY", "MAXIMUS_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET")


def exact_inventory(read, expected):
    result = read(VERSIONS.rstrip("/") + "?page=1&per_page=20")
    rows, info = result.get("result"), result.get("result_info")
    require(isinstance(rows, list) and isinstance(info, dict)
            and info.get("page") == 1 and type(info.get("total_count")) is int
            and info["total_count"] == len(rows) == len(expected),
            "LIVE_INVENTORY_MISMATCH")
    ids = [version_id(row.get("id")) for row in rows if isinstance(row, dict)]
    require(len(ids) == len(rows) and len(set(ids)) == len(ids)
            and set(ids) == set(expected), "LIVE_INVENTORY_MISMATCH")


def require_registered(info):
    require(isinstance(info, dict) and info.get("identity") is True
            and info.get("url") == APPROVED_URL
            and info.get("has_custom_certificate") is False
            and type(info.get("max_connections")) is int and info["max_connections"] == 1
            and info.get("allowed_updates") == ["message"]
            and type(info.get("pending_update_count")) is int
            and info["pending_update_count"] >= 0
            and info.get("last_error_date") is None
            and info.get("last_synchronization_error_date") is None,
            "LIVE_TELEGRAM_CONFIGURATION_MISMATCH")


def live_payload(previous, module_bytes, *, digest=CANDIDATE_DIGEST):
    require(module_digest(module_bytes) == digest and digest != INITIAL_DIGEST,
            "LIVE_CANDIDATE_DIGEST_MISMATCH")
    baseline = exact_module(previous, PREVIOUS, INITIAL_DIGEST)
    bindings_by_name(previous, True)
    limits = runtime_contract(previous, initial=False)
    require(not previous.get("migrations"), "LIVE_MIGRATION_FORBIDDEN")
    module = {"name": baseline["name"], "content_type": "application/javascript+module",
              "content_base64": base64.b64encode(module_bytes).decode("ascii")}
    payload = {"deploy": False, "main_module": module["name"], "modules": [module],
               "compatibility_date": "2026-12-01", "compatibility_flags": [],
               "usage_model": "standard",
               "bindings": [{"name": name, "type": "inherit", "version_id": PREVIOUS}
                            for name in INHERITED] +
                           [{"name": "MAXIMUS_ENABLED", "type": "plain_text", "text": "1"}]}
    if limits is not None:
        payload["limits"] = limits.copy()
    return payload


def verify_live_version(previous, target, target_id, module_bytes, *, digest=CANDIDATE_DIGEST):
    target_id = version_id(target_id)
    require(target_id not in {INITIAL_VERSION, PREVIOUS} and target.get("id") == target_id,
            "LIVE_VERSION_NOT_NEW")
    payload = live_payload(previous, module_bytes, digest=digest)
    require(not target.get("migrations"), "LIVE_MIGRATION_FORBIDDEN")
    require(bindings_by_name(previous, True) == bindings_by_name(target, True),
            "LIVE_NAMESPACE_CHANGED")
    require(runtime_contract(previous, initial=False) == runtime_contract(target, initial=False),
            "LIVE_RUNTIME_CHANGED")
    require(exact_module(target, target_id, digest) == payload["modules"][0],
            "LIVE_MODULE_CHANGED")
    return True


def stage_live_once(read, create, read_telegram, admit, module_bytes, *, digest=CANDIDATE_DIGEST,
                    verify_deployment=verify_trial_deployment):
    """One explicit upload, no deployment. Injected calls only; no secrets.

    Caller must independently authorize exact reviewed source and trusted main.
    Version inventory is intentionally restricted to the first live update.
    """
    base = {INITIAL_VERSION, PREVIOUS}

    def boundary(expected):
        require(admit() is True, "LIVE_ADMISSION_REFUSED")
        exact_inventory(read, expected)
        require(verify_deployment(read, PREVIOUS, PREVIOUS_DEPLOYMENT,
                                  window=PREVIOUS_WINDOW) is True, "LIVE_ACTIVE_CHANGED")
        require_registered(read_telegram())

    boundary(base)
    initial = read(VERSIONS + INITIAL_VERSION + "?include=modules").get("result")
    previous = read(VERSIONS + PREVIOUS + "?include=modules").get("result")
    verify_staged(initial, previous, PREVIOUS, digest=INITIAL_DIGEST)
    payload = live_payload(previous, module_bytes, digest=digest)
    settings = read("scripts/" + WORKER + "/settings").get("result")
    require(bindings_by_name(settings, True) == bindings_by_name(previous, True),
            "LIVE_ACTIVE_NAMESPACE_CHANGED")
    route = read("scripts/" + WORKER + "/subdomain").get("result")
    require(isinstance(route, dict) and route.get("enabled") is True
            and route.get("previews_enabled") is False, "LIVE_ROUTE_CHANGED")
    boundary(base)
    try:
        # Exactly one create, deploy=false, no automatic retry.
        response = create(VERSIONS.rstrip("/"), payload)
        require(isinstance(response, dict) and isinstance(response.get("result"), dict),
                "LIVE_STAGE_WRITE_UNCERTAIN")
        target_id = version_id(response["result"].get("id"))
        require(target_id not in base, "LIVE_VERSION_NOT_NEW")
        target = read(VERSIONS + target_id + "?include=modules").get("result")
        require(isinstance(target, dict), "LIVE_VERSION_READBACK_REQUIRED")
        verify_live_version(previous, target, target_id, module_bytes, digest=digest)
        boundary(base | {target_id})
        return {"status": "STAGED_LIVE_UPDATE_VERIFIED", "version": target_id,
                "previous_version": PREVIOUS, "module_sha256": digest,
                "active_unchanged": True, "webhook_unchanged": True}
    except Exception:
        raise Refuse("LIVE_STAGE_REVIEW_REQUIRED") from None
