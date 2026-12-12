"""Bounded activation transport, with no executable production entrypoint.

Use only after an exact staged UUID is linked to a successful staging run.
No automatic retry, no force, no valid Telegram update in probes.
"""
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener
from maximus_deploy import Cloudflare, NoRedirect, PROBE_AGENT, WORKER, require, Refuse, active_version, preflight
from maximus_activate import APPROVED_URL, DEPLOYMENTS, VERSIONS
from maximus_deployment_confirmation import previous_deployment, confirm_deployment
from maximus_stage import SECRET, INITIAL_DIGEST, bindings_by_name, verify_staged
from maximus_version_safety import INITIAL_VERSION, version_id


class _ExactDeploymentCloudflare(Cloudflare):
    def __init__(self, account, token, target):
        super().__init__(account, token)
        self.target = version_id(target)
        self.write_attempted = False

    def create_deployment(self, path, payload):
        expected = {"strategy": "percentage",
                    "versions": [{"version_id": self.target, "percentage": 100}]}
        require(path == DEPLOYMENTS and payload == expected, "UNAPPROVED_DEPLOYMENT_WRITE")
        require(not self.write_attempted, "DEPLOYMENT_WRITE_ALREADY_ATTEMPTED")
        self.write_attempted = True
        previous = previous_deployment(self.read, self.target, **getattr(self, 'previous_guard', {}))
        request = Request(self.base + DEPLOYMENTS,
                          data=json.dumps(expected, separators=(",", ":")).encode(),
                          headers={"Authorization": "Bearer " + self.token,
                                   "Accept": "application/json",
                                   "Content-Type": "application/json",
                                   "User-Agent": PROBE_AGENT}, method="POST")
        try:
            with self.opener.open(request, timeout=60) as response:
                raw = response.read(4_000_001)
            require(len(raw) <= 4_000_000, "DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED")
            data = json.loads(raw)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            print("MAXIMUS_DEPLOY_HTTP_STATUS", code, flush=True)
            raise Refuse("DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED") from None
        except (URLError, OSError, ValueError):
            print("MAXIMUS_DEPLOY_ACK_PROFILE", "transport_or_json_error", flush=True)
            raise Refuse("DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED") from None
        # The real API has returned success + ID but a different result shape.
        # Treat POST only as an acknowledgement of that ID. Do not infer traffic
        # from it: independently require canonical list/detail/list agreement.
        result = data.get("result") if isinstance(data, dict) else None
        obj = result if isinstance(result, dict) else {}
        from maximus_deploy import UUID
        flags = (
            ("success", isinstance(data, dict) and data.get("success") is True),
            ("result_object", isinstance(result, dict)),
            ("id_valid", isinstance(obj.get("id"), str) and UUID.fullmatch(obj["id"]) is not None),
            ("strategy_exact", obj.get("strategy") == "percentage"),
            ("versions_exact", obj.get("versions") == expected["versions"]),
        )
        print("MAXIMUS_DEPLOY_ACK_PROFILE", " ".join(
            key + "=" + str(int(value)) for key, value in flags), flush=True)
        require(all(value for _, value in flags[:3]), "DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED")
        try:
            deployment = confirm_deployment(self.read, obj["id"], self.target, previous)
        except Exception:
            raise Refuse("DEPLOY_WRITE_UNCERTAIN_READBACK_REQUIRED") from None
        print("MAXIMUS_DEPLOY_CONFIRMATION", "EXACT_LIST_DETAIL_LIST_VERIFIED", flush=True)
        # Return only a canonical response derived from verified GET evidence.
        return {"success": True, "result": {"id": deployment, **expected}}



class ActivationCloudflare(_ExactDeploymentCloudflare):
    def __init__(self, account, token, target):
        super().__init__(account, token, target)
        require(self.target != INITIAL_VERSION, "EXACT_STAGED_VERSION_REQUIRED")


class RollbackCloudflare(_ExactDeploymentCloudflare):
    """Only the fixed original disabled UUID, never an arbitrary target."""
    def __init__(self, account, token):
        super().__init__(account, token, INITIAL_VERSION)


def probe_enabled(url, secret, opener=None):
    """The authenticated body is exactly {}; it cannot reach the DO or sendMessage."""
    require(url == APPROVED_URL, "APPROVED_WORKER_REQUIRED")
    require(isinstance(secret, str) and SECRET.fullmatch(secret) is not None,
            "INVALID_WEBHOOK_SECRET")
    opener = opener if opener is not None else build_opener(NoRedirect())
    result = {}
    exact = True
    for name, auth, status, body in (("unauthorized", False, 403, b"Forbidden"),
                                     ("authenticated_invalid", True, 400, b"Invalid request")):
        headers = {"User-Agent": PROBE_AGENT, "Accept": "text/plain",
                   "Content-Type": "application/json"}
        if auth:
            headers["X-Telegram-Bot-Api-Secret-Token"] = secret
        request = Request(APPROVED_URL, data=b"{}", headers=headers, method="POST")
        try:
            try:
                response = opener.open(request, timeout=15)
            except HTTPError as exc:
                response = exc
            with response:
                actual = response.code
                returned = response.read(4097)
                cache = {v.strip().lower() for v in response.headers.get("Cache-Control", "").split(",")}
                challenge = response.headers.get("cf-mitigated", "").lower() == "challenge"
            result[name] = actual
            exact = exact and actual == status and returned == body and "no-store" in cache and not challenge
        except (URLError, OSError, ValueError):
            result[name] = None
            exact = False
    result["exact_body_no_store"] = exact
    return result


def verify_enabled_state(read, target, secret, *, digest=INITIAL_DIGEST, probe=probe_enabled):
    target = version_id(target)
    require(target != INITIAL_VERSION, "EXACT_STAGED_VERSION_REQUIRED")
    exists, url = preflight(read)
    require(exists and url + "/telegram" == APPROVED_URL, "APPROVED_WORKER_REQUIRED")
    require(active_version(read) == target, "ACTIVE_VERSION_CHANGED")
    initial = read(VERSIONS + INITIAL_VERSION + "?include=modules").get("result")
    staged = read(VERSIONS + target + "?include=modules").get("result")
    require(isinstance(initial, dict) and isinstance(staged, dict), "VERSION_METADATA_REQUIRED")
    verify_staged(initial, staged, target, digest=digest)
    settings = read("scripts/" + WORKER + "/settings").get("result")
    require(bindings_by_name(settings, True) == bindings_by_name(initial, False),
            "ACTIVE_NAMESPACE_MISMATCH")
    route = read("scripts/" + WORKER + "/subdomain").get("result")
    require(isinstance(route, dict) and route.get("enabled") is True
            and route.get("previews_enabled") is False, "ROUTE_READBACK_REQUIRED")
    evidence = probe(APPROVED_URL, secret)
    require(isinstance(evidence, dict) and evidence.get("unauthorized") == 403
            and evidence.get("authenticated_invalid") == 400
            and evidence.get("exact_body_no_store") is True, "ENABLED_PROBE_FAILED")
    require(active_version(read) == target, "ACTIVE_VERSION_CHANGED")
    return {"version": target, "module_sha256": digest, "enabled": True,
            "bindings_verified": True, "namespace_verified": True,
            "unauthorized_status": 403, "authenticated_invalid_status": 400}
