import unittest
from datetime import timedelta
from unittest.mock import patch, Mock
from maximus_deploy import Refuse
from maximus_live_snapshot import ACCEPTED_DEPLOYMENT
from maximus_stage_recovery import stamp
from maximus_migration_acceptance import accept_migration, OWNER_TEST, NETWORK
from test_maximus_migration_restore import (NEW, DATA, NEW_DATA, WINDOW,
    DEPLOY, ACTIVATION_WINDOW, ROLLBACK, ROLLBACK_WINDOW, RESTORE)

RESTORE_WINDOW = ("2026-12-14T09:39:00Z", "2026-12-14T09:41:00Z")
NOW = stamp(RESTORE_WINDOW[1]) + timedelta(seconds=300)
GOOD_PROBE = {"unauthorized": 403, "authenticated_invalid": 400, "exact_body_no_store": True}


class MigrationAcceptance(unittest.TestCase):
    def invoke(self, *, change=None, snapshots=None, probe_result=GOOD_PROBE):
        read, telegram, admit = Mock(), Mock(), Mock()
        probe = Mock(return_value=probe_result)
        snapshot = Mock(side_effect=snapshots) if snapshots is not None else Mock(return_value=("inventory", "namespace"))
        args = dict(read=read, telegram=telegram, probe=probe, admit=admit,
                    target=NEW, accepted_bytes=DATA, data=NEW_DATA, stage_window=WINDOW,
                    activation_id=DEPLOY, activation_window=ACTIVATION_WINDOW,
                    rollback_id=ROLLBACK, rollback_window=ROLLBACK_WINDOW,
                    restoration_id=RESTORE, restoration_window=RESTORE_WINDOW,
                    owner_test=OWNER_TEST, network=NETWORK[1], now=NOW)
        args.update(change or {})
        with patch("maximus_migration_acceptance.verified_snapshot",
                   return_value=(snapshot, None, stamp(WINDOW[1]))) as verifier:
            try:
                result = accept_migration(**args)
            finally:
                self.verifier, self.snapshot, self.probe = verifier, snapshot, probe
        return result

    def test_exact_readback_and_explicit_limitations(self):
        result = self.invoke()
        self.assertEqual(result["status"], "MIGRATION_ACCEPTANCE_READBACK_VERIFIED")
        self.assertEqual(result["deployment_id"], RESTORE)
        self.assertEqual(result["network_attestation"], NETWORK[1])
        self.assertEqual(self.snapshot.call_count, 2)
        for call in self.snapshot.call_args_list:
            self.assertEqual(call.args, (RESTORE, NEW,
                tuple(stamp(x).isoformat() for x in RESTORE_WINDOW)))
        self.probe.assert_called_once_with()
        for flag in ("real_delivery_independently_verified", "global_propagation_verified",
                     "storage_contents_verified", "storage_restored", "deployment_write_attempted"):
            self.assertIs(result[flag], False)
        for flag in ("owner_real_test_attested", "owner_pc_off_attested", "namespace_verified"):
            self.assertIs(result[flag], True)

    def test_refuse_before_provider_reads(self):
        self.invoke()  # Positive baseline before negative checks.
        for change, reason in (
                ({"owner_test": ""}, "MIGRATION_ACCEPTANCE_OWNER_REQUIRED"),
                ({"network": "unknown"}, "MIGRATION_ACCEPTANCE_OWNER_REQUIRED"),
                ({"restoration_id": ROLLBACK}, "MIGRATION_ACCEPTANCE_ORIGIN_REQUIRED"),
                ({"restoration_id": ACCEPTED_DEPLOYMENT}, "MIGRATION_ACCEPTANCE_ORIGIN_REQUIRED"),
                ({"restoration_window": ACTIVATION_WINDOW}, "MIGRATION_ACCEPTANCE_TIME_REQUIRED"),
                ({"now": NOW - timedelta(seconds=1)}, "MIGRATION_ACCEPTANCE_PROPAGATION_WINDOW_REQUIRED")):
            with self.subTest(change=change), self.assertRaisesRegex(Refuse, "^" + reason + "$"):
                self.invoke(change=change)
            self.verifier.assert_not_called()
            self.probe.assert_not_called()

    def test_refuse_changed_state_and_invalid_probe(self):
        self.invoke()
        with self.assertRaisesRegex(Refuse, "^MIGRATION_ACCEPTANCE_STATE_CHANGED$"):
            self.invoke(snapshots=[("inventory", "namespace"), ("other", "namespace")])
        with self.assertRaises(Refuse):
            self.invoke(probe_result={"unauthorized": 200})
        self.assertEqual(self.snapshot.call_count, 1)


if __name__ == "__main__":
    unittest.main()
