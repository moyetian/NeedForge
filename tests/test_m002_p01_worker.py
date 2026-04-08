from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.store import ControlPlaneStore
from app.worker import build_attempt_worker_service


class AttemptWorkerServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_claim_next_queue_entry_marks_attempt_running_and_updates_lease(self) -> None:
        run = self.store.create_run(keyword="habit tracker")
        attempt, queue_entry = self.store.enqueue_run(
            run.id,
            trigger="manual",
            requested_phase="P02",
            metadata={"requested_by": "tester"},
        )

        claimed_queue, claimed_attempt = self.store.claim_next_queue_entry(
            "worker-a",
            lease_expires_at="2026-04-04T08:00:00+00:00",
            metadata={"slot": 1},
        )
        assert claimed_queue is not None
        assert claimed_attempt is not None

        self.assertEqual(claimed_queue.id, queue_entry.id)
        self.assertEqual(claimed_queue.status, "claimed")
        self.assertEqual(claimed_queue.worker_id, "worker-a")
        self.assertEqual(claimed_attempt.id, attempt.id)
        self.assertEqual(claimed_attempt.status, "running")
        self.assertEqual(claimed_attempt.worker_id, "worker-a")
        self.assertEqual(claimed_attempt.lease_expires_at, "2026-04-04T08:00:00+00:00")
        self.assertEqual(claimed_attempt.metadata["slot"], 1)

        persisted_run = self.store.get_run(run.id)
        self.assertIsNotNone(persisted_run)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "running")
        self.assertEqual(persisted_run.current_phase, "P02")

        worker_lease = self.store.get_worker_lease("worker-a")
        self.assertIsNotNone(worker_lease)
        assert worker_lease is not None
        self.assertEqual(worker_lease.status, "running")
        self.assertEqual(worker_lease.run_id, run.id)
        self.assertEqual(worker_lease.attempt_id, attempt.id)
        self.assertEqual(worker_lease.metadata["slot"], 1)

    def test_worker_heartbeat_refreshes_attempt_and_lease(self) -> None:
        run = self.store.create_run(keyword="goal tracker")
        attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P03")
        claimed_queue, claimed_attempt = self.store.claim_next_queue_entry(
            "worker-heartbeat",
            lease_expires_at="2026-04-04T08:00:00+00:00",
        )
        assert claimed_queue is not None
        assert claimed_attempt is not None

        updated_attempt = build_attempt_worker_service(self.store).heartbeat(
            attempt.id,
            worker_id="worker-heartbeat",
            lease_duration_seconds=120,
            metadata={"pulse": 2},
        )

        self.assertIsNotNone(updated_attempt)
        assert updated_attempt is not None
        self.assertEqual(updated_attempt.status, "running")
        self.assertEqual(updated_attempt.worker_id, "worker-heartbeat")
        self.assertEqual(updated_attempt.metadata["pulse"], 2)
        self.assertIsNotNone(updated_attempt.heartbeat_at)

        worker_lease = self.store.get_worker_lease("worker-heartbeat")
        self.assertIsNotNone(worker_lease)
        assert worker_lease is not None
        self.assertEqual(worker_lease.status, "running")
        self.assertEqual(worker_lease.metadata["pulse"], 2)

        detail = self.store.get_run_detail(run.id)
        self.assertIsNotNone(detail)
        assert detail is not None
        event_types = [event.event_type for event in detail.events]
        self.assertIn("attempt-heartbeat", event_types)

    def test_process_next_completes_attempt_and_releases_worker(self) -> None:
        run = self.store.create_run(keyword="routine tracker")
        self.store.enqueue_run(run.id, requested_phase="P04", metadata={"source": "queue"})

        result = build_attempt_worker_service(self.store).process_next(
            worker_id="worker-complete",
            lease_duration_seconds=90,
            metadata={"executor": "test"},
            handler=lambda attempt: {"attempt_id": attempt.id, "status": "done"},
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["result"]["status"], "done")
        self.assertEqual(result["attempt"]["status"], "completed")
        self.assertEqual(result["queue_entry"]["status"], "completed")
        self.assertEqual(result["worker_lease"]["status"], "idle")

        attempts = self.store.list_run_attempts(run.id)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].status, "completed")
        queue_entries = self.store.list_queue_entries()
        self.assertEqual(queue_entries[0].status, "completed")

        worker_lease = self.store.get_worker_lease("worker-complete")
        self.assertIsNotNone(worker_lease)
        assert worker_lease is not None
        self.assertEqual(worker_lease.status, "idle")
        self.assertIsNone(worker_lease.run_id)
        self.assertEqual(worker_lease.metadata["last_attempt_id"], attempts[0].id)

        detail = self.store.get_run_detail(run.id)
        self.assertIsNotNone(detail)
        assert detail is not None
        event_types = [event.event_type for event in detail.events]
        self.assertIn("attempt-claimed", event_types)
        self.assertIn("attempt-completed", event_types)

    def test_process_next_marks_failure_and_sets_run_failed(self) -> None:
        run = self.store.create_run(keyword="failing tracker")
        self.store.enqueue_run(run.id, requested_phase="P05")

        def _boom(_attempt):  # type: ignore[no-untyped-def]
            raise RuntimeError("worker exploded")

        with self.assertRaisesRegex(RuntimeError, "worker exploded"):
            build_attempt_worker_service(self.store).process_next(
                worker_id="worker-fail",
                lease_duration_seconds=45,
                handler=_boom,
                error_code="worker_boom",
            )

        attempts = self.store.list_run_attempts(run.id)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].status, "failed")
        self.assertEqual(attempts[0].error_code, "worker_boom")
        self.assertEqual(attempts[0].error_message, "worker exploded")

        queue_entries = self.store.list_queue_entries()
        self.assertEqual(queue_entries[0].status, "failed")

        persisted_run = self.store.get_run(run.id)
        self.assertIsNotNone(persisted_run)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "failed")
        self.assertEqual(persisted_run.current_phase, "P05")
        self.assertEqual(persisted_run.last_error_code, "worker_boom")

        worker_lease = self.store.get_worker_lease("worker-fail")
        self.assertIsNotNone(worker_lease)
        assert worker_lease is not None
        self.assertEqual(worker_lease.status, "idle")
        self.assertEqual(worker_lease.metadata["last_error_code"], "worker_boom")


if __name__ == "__main__":
    unittest.main()
