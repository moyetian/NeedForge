from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.store import ControlPlaneStore


class M002DurableExecutionStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_enqueue_run_creates_attempt_and_queue_entry(self) -> None:
        run = self.store.create_run(keyword="habit tracker")

        attempt, queue_entry = self.store.enqueue_run(
            run.id,
            trigger="manual",
            requested_phase="P02",
            priority=50,
            metadata={"requested_by": "user"},
        )

        self.assertEqual(attempt.run_id, run.id)
        self.assertEqual(attempt.attempt_number, 1)
        self.assertEqual(attempt.status, "queued")
        self.assertEqual(attempt.requested_phase, "P02")
        self.assertEqual(attempt.metadata["requested_by"], "user")

        self.assertEqual(queue_entry.run_id, run.id)
        self.assertEqual(queue_entry.attempt_id, attempt.id)
        self.assertEqual(queue_entry.status, "queued")
        self.assertEqual(queue_entry.priority, 50)

        persisted_run = self.store.get_run(run.id)
        self.assertIsNotNone(persisted_run)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "queued")
        self.assertEqual(persisted_run.current_phase, "P02")

    def test_create_run_attempt_increments_attempt_number_per_run(self) -> None:
        run = self.store.create_run(keyword="goal tracker")

        first = self.store.create_run_attempt(run.id, status="queued", trigger="manual")
        second = self.store.create_run_attempt(run.id, status="queued", trigger="retry")

        self.assertEqual(first.attempt_number, 1)
        self.assertEqual(second.attempt_number, 2)
        self.assertEqual([attempt.attempt_number for attempt in self.store.list_run_attempts(run.id)], [1, 2])

    def test_update_run_attempt_records_worker_and_final_error(self) -> None:
        run = self.store.create_run(keyword="routine tracker")
        attempt = self.store.create_run_attempt(run.id, status="queued", trigger="manual")

        running = self.store.update_run_attempt(
            attempt.id,
            status="running",
            worker_id="worker-main",
            lease_expires_at="2026-04-04T08:00:00+00:00",
        )
        failed = self.store.update_run_attempt(
            attempt.id,
            status="failed",
            worker_id="worker-main",
            error_code="lease_timeout",
            error_message="worker lease expired before completion",
        )

        self.assertIsNotNone(running)
        assert running is not None
        self.assertEqual(running.status, "running")
        self.assertEqual(running.worker_id, "worker-main")
        self.assertIsNotNone(running.started_at)

        self.assertIsNotNone(failed)
        assert failed is not None
        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.error_code, "lease_timeout")
        self.assertEqual(failed.error_message, "worker lease expired before completion")
        self.assertIsNotNone(failed.finished_at)

    def test_upsert_worker_lease_persists_latest_assignment(self) -> None:
        run = self.store.create_run(keyword="habit tracker")
        attempt = self.store.create_run_attempt(run.id, status="running", trigger="manual")

        first = self.store.upsert_worker_lease(
            "worker-a",
            status="running",
            run_id=run.id,
            attempt_id=attempt.id,
            lease_expires_at="2026-04-04T08:00:00+00:00",
            metadata={"slot": 1},
        )
        second = self.store.upsert_worker_lease(
            "worker-a",
            status="idle",
            lease_expires_at="2026-04-04T09:00:00+00:00",
            metadata={"slot": 2},
        )

        self.assertEqual(first.status, "running")
        self.assertEqual(first.run_id, run.id)
        self.assertEqual(first.metadata["slot"], 1)

        self.assertEqual(second.status, "idle")
        self.assertIsNone(second.run_id)
        self.assertEqual(second.metadata["slot"], 2)
        self.assertEqual(len(self.store.list_worker_leases()), 1)

    def test_cancel_attempt_marks_queue_entry_and_run_cancelled(self) -> None:
        run = self.store.create_run(keyword="goal tracker")
        attempt, queue_entry = self.store.enqueue_run(run.id, requested_phase="P03")

        cancelled_attempt, cancelled_queue, worker_lease = self.store.cancel_attempt(
            run.id,
            attempt_id=attempt.id,
            cancelled_by="tester",
            reason="operator stop",
        )

        self.assertEqual(cancelled_attempt.status, "cancelled")
        self.assertEqual(cancelled_attempt.error_code, "cancelled")
        self.assertEqual(cancelled_attempt.error_message, "operator stop")
        self.assertEqual(cancelled_attempt.metadata["cancelled_by"], "tester")
        self.assertEqual(cancelled_attempt.metadata["cancellation_reason"], "operator stop")
        self.assertIsNotNone(cancelled_attempt.finished_at)

        self.assertIsNotNone(cancelled_queue)
        assert cancelled_queue is not None
        self.assertEqual(cancelled_queue.id, queue_entry.id)
        self.assertEqual(cancelled_queue.status, "cancelled")
        self.assertIsNone(worker_lease)

        persisted_run = self.store.get_run(run.id)
        self.assertIsNotNone(persisted_run)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "cancelled")
        self.assertEqual(persisted_run.current_phase, "P03")

    def test_retry_run_creates_new_attempt_from_terminal_attempt(self) -> None:
        run = self.store.create_run(keyword="routine tracker")
        first_attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P04")
        self.store.cancel_attempt(run.id, attempt_id=first_attempt.id, reason="reset for retry")

        retry_attempt, retry_queue = self.store.retry_run(
            run.id,
            requested_phase="P05",
            priority=10,
            metadata={"requested_by": "tester"},
        )

        self.assertEqual(retry_attempt.attempt_number, 2)
        self.assertEqual(retry_attempt.trigger, "retry")
        self.assertEqual(retry_attempt.status, "queued")
        self.assertEqual(retry_attempt.requested_phase, "P05")
        self.assertEqual(retry_attempt.metadata["requested_by"], "tester")
        self.assertEqual(retry_attempt.metadata["retry_from_attempt_id"], first_attempt.id)
        self.assertEqual(retry_attempt.metadata["retry_from_attempt_number"], 1)
        self.assertEqual(retry_attempt.metadata["retry_from_status"], "cancelled")

        self.assertEqual(retry_queue.status, "queued")
        self.assertEqual(retry_queue.priority, 10)

        attempts = self.store.list_run_attempts(run.id)
        self.assertEqual([attempt.attempt_number for attempt in attempts], [1, 2])

    def test_retry_run_caps_requested_phase_to_p05_when_template_reconciliation_is_pending(self) -> None:
        run = self.store.create_run(keyword="routine tracker", constraints={"template_id": "react-fastapi-sqlite"})
        self.store.transition_run(run.id, status="completed", current_phase="P06", message="done")
        self.store.update_run_template_selection(run.id, template_id="nextjs-supabase", updated_by="store-test")
        first_attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P06")
        self.store.cancel_attempt(run.id, attempt_id=first_attempt.id, reason="requeue after template change")

        retry_attempt, _retry_queue = self.store.retry_run(
            run.id,
            attempt_id=first_attempt.id,
            requested_phase="P06",
        )

        self.assertEqual(retry_attempt.requested_phase, "P05")
        self.assertEqual(retry_attempt.metadata["template_reconciliation"]["required_phase"], "P05")


if __name__ == "__main__":
    unittest.main()
