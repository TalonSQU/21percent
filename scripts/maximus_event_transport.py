"""First event delta: restricted staging transport, no production entrypoint."""
import re
from maximus_activate import VERSIONS, DEPLOYMENTS
from maximus_deploy import WORKER, require
from maximus_event_stage import (BASE_IDS, RESTORED_VERSION, RESTORATION_DEPLOYMENT,
    RESTORATION_WINDOW, STAGE_WINDOW, check_bytes, event_payload)
from maximus_live_entry import LiveStagingCloudflare
from maximus_live_stage import exact_inventory, require_registered
from maximus_live_activate import verify_route
from maximus_cutover_provenance import verify_trial_deployment
from maximus_stage import bindings_by_name
from maximus_stage_recovery import stamp
from maximus_version_safety import version_id

LIST = VERSIONS.rstrip("/") + "?page=1&per_page=20"
ACTIVE = VERSIONS + RESTORED_VERSION + "?include=modules"
READS = frozenset({LIST, ACTIVE, DEPLOYMENTS + "?per_page=1",
                   DEPLOYMENTS + "/" + RESTORATION_DEPLOYMENT, "subdomain",
                   "scripts/" + WORKER + "/settings",
                   "scripts/" + WORKER + "/subdomain"})
INVENTORY_PATH = re.compile(
    r"workers\?page=(?:[1-9]|[1-9][0-9]|100)&per_page=100&order_by=name&order=asc")


class EventStagingCloudflare(LiveStagingCloudflare):
    """Caller must separately establish exact owner/source/build admission."""

    def __init__(self, account, token, old, new, admission, telegram):
        require(type(old) is bytes and type(new) is bytes
                and callable(admission) and callable(telegram),
                "EVENT_TRANSPORT_INPUT_REQUIRED")
        check_bytes(old, new)
        super().__init__(account, token)
        self._old, self._new = old, new
        self._admission, self._telegram = admission, telegram
        self._target = None

    def read(self, path):
        target_path = (VERSIONS + self._target + "?include=modules"
                       if self._target is not None else None)
        require(isinstance(path, str) and (path in READS or path == target_path
                or INVENTORY_PATH.fullmatch(path) is not None),
                "EVENT_TRANSPORT_READ_REFUSED")
        return super().read(path)

    def _active_deployment(self):
        require(verify_trial_deployment(self.read, RESTORED_VERSION,
                RESTORATION_DEPLOYMENT, window=RESTORATION_WINDOW) is True,
                "EVENT_TRANSPORT_ACTIVE_CHANGED")

    def create_version(self, path, payload):
        require(not self.attempted and self._target is None
                and path == VERSIONS.rstrip("/") and isinstance(payload, dict),
                "EVENT_TRANSPORT_WRITE_REFUSED")
        require(self._admission() is True, "EVENT_TRANSPORT_ADMISSION_REQUIRED")
        exact_inventory(self.read, BASE_IDS)
        self._active_deployment()
        active = self.read(ACTIVE).get("result")
        require(isinstance(active, dict) and active.get("id") == RESTORED_VERSION
                and stamp(STAGE_WINDOW[0]) <= stamp(active.get("created_on"))
                <= stamp(STAGE_WINDOW[1]), "EVENT_TRANSPORT_ORIGIN_CHANGED")
        expected = event_payload(active, self._old, self._new)
        require(payload == expected, "EVENT_TRANSPORT_PAYLOAD_REFUSED")
        verify_route(self.read, bindings_by_name(active, True))
        require_registered(self._telegram())
        exact_inventory(self.read, BASE_IDS)
        require(self._admission() is True, "EVENT_TRANSPORT_ADMISSION_REQUIRED")
        self._active_deployment()
        # The superclass consumes the single attempt before opening POST.
        # No retry or activation. The caller treats uncertainty as REVIEW.
        result = super().create_version(path, expected)
        uid = version_id(result["result"]["id"])
        require(uid not in BASE_IDS, "EVENT_TRANSPORT_NEW_VERSION_REQUIRED")
        self._target = uid
        return result
