from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class DurableExecutionApiTests(unittest.TestCase):
    def test_enqueue_api_creates_attempt_and_queue_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/enqueue", route_paths)
                payload = main_module.enqueue_run(
                    run.id,
                    main_module.EnqueueRunRequest(requested_phase="P03", priority=25, metadata={"requested_by": "api"}),
                )["item"]
                self.assertEqual(payload["attempt"]["status"], "queued")
                self.assertEqual(payload["attempt"]["requested_phase"], "P03")
                self.assertEqual(payload["attempt"]["metadata"]["requested_by"], "api")
                self.assertEqual(payload["queue_entry"]["status"], "queued")
                self.assertEqual(payload["queue_entry"]["priority"], 25)
            finally:
                main_module.store = original_store

    def test_attempt_history_api_returns_attempts_with_queue_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("goal tracker", {})
            store.enqueue_run(run.id, requested_phase="P04")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/attempts", route_paths)
                payload = main_module.list_run_attempts(run.id)
                self.assertEqual(payload["summary"]["total_attempts"], 1)
                self.assertEqual(payload["summary"]["active_attempts"], 1)
                self.assertEqual(payload["items"][0]["status"], "queued")
                self.assertEqual(payload["items"][0]["queue_entry"]["status"], "queued")
            finally:
                main_module.store = original_store

    def test_cancel_api_cancels_latest_active_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {})
            attempt, _queue_entry = store.enqueue_run(run.id, requested_phase="P05")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/cancel", route_paths)
                payload = main_module.cancel_run(
                    run.id,
                    main_module.CancelRunRequest(attempt_id=attempt.id, cancelled_by="api-test", reason="stop now"),
                )["item"]
                self.assertEqual(payload["attempt"]["status"], "cancelled")
                self.assertEqual(payload["attempt"]["metadata"]["cancelled_by"], "api-test")
                self.assertEqual(payload["queue_entry"]["status"], "cancelled")
            finally:
                main_module.store = original_store

    def test_retry_api_enqueues_new_attempt_from_terminal_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("retry tracker", {})
            attempt, _queue_entry = store.enqueue_run(run.id, requested_phase="P02")
            store.cancel_attempt(run.id, attempt_id=attempt.id, reason="prepare retry")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/retry", route_paths)
                payload = main_module.retry_run(
                    run.id,
                    main_module.RetryRunRequest(requested_phase="P03", priority=5, metadata={"source": "api"}),
                )["item"]
                self.assertEqual(payload["attempt"]["status"], "queued")
                self.assertEqual(payload["attempt"]["trigger"], "retry")
                self.assertEqual(payload["attempt"]["attempt_number"], 2)
                self.assertEqual(payload["attempt"]["requested_phase"], "P03")
                self.assertEqual(payload["attempt"]["metadata"]["retry_from_attempt_number"], 1)
                self.assertEqual(payload["queue_entry"]["priority"], 5)
            finally:
                main_module.store = original_store

    def test_retry_api_rejects_non_terminal_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("busy tracker", {})
            store.enqueue_run(run.id, requested_phase="P02")
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.retry_run(run.id, main_module.RetryRunRequest())
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("cannot retry non-terminal attempt", str(ctx.exception.detail))
            finally:
                main_module.store = original_store


if __name__ == "__main__":
    unittest.main()
