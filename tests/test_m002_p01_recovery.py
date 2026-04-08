from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.recovery import build_attempt_recovery_service
from app.store import ControlPlaneStore


class AttemptRecoveryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_recover_stale_attempt_requeues_claimed_entry(self) -> None:
        run = self.store.create_run(keyword="habit tracker")
        attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P03")
        self.store.claim_next_queue_entry(
            "worker-stale",
            lease_expires_at="2000-01-01T00:00:00+00:00",
            metadata={"slot": 1},
        )

        result = build_attempt_recovery_service(self.store).recover_stale_attempts()

        self.assertEqual(result["recovered_count"], 1)
        recovered_item = result["items"][0]
        self.assertEqual(recovered_item["run_id"], run.id)
        self.assertEqual(recovered_item["attempt_id"], attempt.id)
        self.assertEqual(recovered_item["status"], "recovering")
        self.assertEqual(recovered_item["queue_status"], "queued")
        self.assertEqual(recovered_item["worker_lease_status"], "expired")
        self.assertEqual(recovered_item["previous_worker_id"], "worker-stale")

        recovered_attempt = self.store.get_run_attempt(attempt.id)
        self.assertIsNotNone(recovered_attempt)
        assert recovered_attempt is not None
        self.assertEqual(recovered_attempt.status, "recovering")
        self.assertIsNone(recovered_attempt.worker_id)
        self.assertIsNone(recovered_attempt.lease_expires_at)
        self.assertEqual(recovered_attempt.metadata["recovery_reason"], "lease_expired")

        queue_entry = self.store.get_queue_entry_for_attempt(attempt.id)
        self.assertIsNotNone(queue_entry)
        assert queue_entry is not None
        self.assertEqual(queue_entry.status, "queued")
        self.assertIsNone(queue_entry.worker_id)

        worker_lease = self.store.get_worker_lease("worker-stale")
        self.assertIsNotNone(worker_lease)
        assert worker_lease is not None
        self.assertEqual(worker_lease.status, "expired")
        self.assertIsNone(worker_lease.run_id)
        self.assertIsNone(worker_lease.attempt_id)

        persisted_run = self.store.get_run(run.id)
        self.assertIsNotNone(persisted_run)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "queued")
        self.assertEqual(persisted_run.current_phase, "P03")

        detail = self.store.get_run_detail(run.id)
        self.assertIsNotNone(detail)
        assert detail is not None
        event_types = [event.event_type for event in detail.events]
        self.assertIn("attempt-recovered", event_types)

    def test_recover_stale_attempts_ignores_fresh_leases(self) -> None:
        run = self.store.create_run(keyword="goal tracker")
        self.store.enqueue_run(run.id, requested_phase="P04")
        self.store.claim_next_queue_entry(
            "worker-fresh",
            lease_expires_at="2999-01-01T00:00:00+00:00",
        )

        result = build_attempt_recovery_service(self.store).recover_stale_attempts()

        self.assertEqual(result["recovered_count"], 0)
        self.assertEqual(result["items"], [])

    def test_recovered_attempt_can_be_claimed_again(self) -> None:
        run = self.store.create_run(keyword="routine tracker")
        attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P05")
        self.store.claim_next_queue_entry(
            "worker-old",
            lease_expires_at="2000-01-01T00:00:00+00:00",
        )
        build_attempt_recovery_service(self.store).recover_stale_attempts()

        reclaimed_queue, reclaimed_attempt = self.store.claim_next_queue_entry(
            "worker-new",
            lease_expires_at="2999-01-01T00:00:00+00:00",
        )
        assert reclaimed_queue is not None
        assert reclaimed_attempt is not None

        self.assertEqual(reclaimed_attempt.id, attempt.id)
        self.assertEqual(reclaimed_attempt.status, "running")
        self.assertEqual(reclaimed_attempt.worker_id, "worker-new")
        self.assertEqual(reclaimed_queue.status, "claimed")
        self.assertEqual(reclaimed_queue.worker_id, "worker-new")


if __name__ == "__main__":
    unittest.main()
