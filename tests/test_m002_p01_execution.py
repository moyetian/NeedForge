from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.execution import build_attempt_execution_service
from app.store import ControlPlaneStore


class AttemptExecutionServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_execute_inline_records_completed_attempt_and_events(self) -> None:
        run = self.store.create_run(keyword="habit tracker")

        result, attempt = build_attempt_execution_service(self.store).execute_inline(
            run.id,
            lambda current_attempt: {"attempt_id": current_attempt.id, "status": "ok"},
            trigger="manual",
            requested_phase="P03",
            worker_id="inline-test",
            metadata={"requested_by": "tester"},
        )

        self.assertEqual(result["attempt_id"], attempt.id)
        self.assertEqual(attempt.status, "completed")
        self.assertEqual(attempt.trigger, "manual")
        self.assertEqual(attempt.requested_phase, "P03")
        self.assertEqual(attempt.metadata["requested_by"], "tester")
        self.assertEqual(attempt.metadata["worker_id"], "inline-test")

        attempts = self.store.list_run_attempts(run.id)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].status, "completed")

        detail = self.store.get_run_detail(run.id)
        assert detail is not None
        event_types = [event.event_type for event in detail.events]
        self.assertIn("attempt-created", event_types)
        self.assertIn("attempt-started", event_types)
        self.assertIn("attempt-completed", event_types)

    def test_execute_inline_marks_run_and_attempt_failed(self) -> None:
        run = self.store.create_run(keyword="goal tracker")

        def _boom(_attempt):  # type: ignore[no-untyped-def]
            raise RuntimeError("simulated failure")

        with self.assertRaisesRegex(RuntimeError, "simulated failure"):
            build_attempt_execution_service(self.store).execute_inline(
                run.id,
                _boom,
                trigger="rerun",
                requested_phase="P04",
                worker_id="inline-test",
                metadata={"source": "test"},
                error_code="simulated_error",
            )

        attempts = self.store.list_run_attempts(run.id)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0].status, "failed")
        self.assertEqual(attempts[0].error_code, "simulated_error")
        self.assertEqual(attempts[0].error_message, "simulated failure")

        persisted_run = self.store.get_run(run.id)
        assert persisted_run is not None
        self.assertEqual(persisted_run.status, "failed")
        self.assertEqual(persisted_run.current_phase, "P04")
        self.assertEqual(persisted_run.last_error_code, "simulated_error")

        detail = self.store.get_run_detail(run.id)
        assert detail is not None
        event_types = [event.event_type for event in detail.events]
        self.assertIn("attempt-failed", event_types)
        self.assertIn("transition", event_types)


if __name__ == "__main__":
    unittest.main()
