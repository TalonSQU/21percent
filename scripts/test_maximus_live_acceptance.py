import unittest
from unittest.mock import patch
from datetime import timedelta
from maximus_deploy import Refuse
from maximus_stage_recovery import stamp
from maximus_live_acceptance import (owner_acceptance, accepted_live, OWNER_TEST, SCOPE, PRIVACY)

TARGET = "32345678-1234-1234-1234-123456789abc"
DEPLOY = "42345678-1234-1234-1234-123456789abc"
STAGE = (stamp("2026-12-12T21:00:00Z"), stamp("2026-12-12T21:01:00Z"))
ACTIVE = (stamp("2026-12-12T21:02:00Z"), stamp("2026-12-12T21:03:00Z"))


class Acceptance(unittest.TestCase):
    def test_owner_explicit_checks_scope_privacy_and_network(self):
        env = {"OWNER_TEST": OWNER_TEST, "RELEASE_SCOPE": SCOPE,
               "PRIVACY_REVIEW": PRIVACY, "NETWORK_ACCEPTANCE": "RF_NO_VPN_NOT_VERIFIED"}
        self.assertEqual(owner_acceptance(env), "RF_NO_VPN_NOT_VERIFIED")
        for key in env:
            with self.assertRaises(Refuse):
                owner_acceptance(env | {key: ""})

    def test_readonly_acceptance_requires_time_and_stable_verified_deployment(self):
        for mode in ("ok", "early", "drift", "probe", "admission"):
            with self.subTest(mode=mode), \
                 patch("maximus_live_acceptance.staged_pair", return_value="namespace"), \
                 patch("maximus_live_acceptance.verify_route"), \
                 patch("maximus_live_acceptance.require_registered"), \
                 patch("maximus_live_acceptance.verify_trial_deployment",
                       side_effect=[True, mode != "drift"]):
                probe = lambda: {"unauthorized": 403, "authenticated_invalid": 400,
                                 "exact_body_no_store": mode != "probe"}
                args = (None, lambda: {}, probe, lambda: mode != "admission",
                        TARGET, DEPLOY, b"fixture", STAGE, ACTIVE)
                now = ACTIVE[1] + timedelta(seconds=299 if mode == "early" else 300)
                if mode == "ok":
                    result = accepted_live(*args, now=now)
                    self.assertEqual(result["status"], "LIVE_RELEASE_ACCEPTANCE_VERIFIED")
                    self.assertFalse(result["write_attempted"])
                else:
                    with self.assertRaises(Refuse):
                        accepted_live(*args, now=now)


if __name__ == "__main__":
    unittest.main()
