from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class HistoryAndOpsApiTests(unittest.TestCase):
    def test_list_runs_api_returns_filtered_items_and_ops_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            queued_run = store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
            store.enqueue_run(queued_run.id, requested_phase="P03", metadata={"requested_by": "api"})
            store.create_run("focus timer", {"template_id": "nextjs-supabase"})

            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs", route_paths)

                payload = main_module.list_runs(
                    keyword="habit",
                    status="queued",
                    template_id="react-fastapi-sqlite",
                    limit=10,
                )

                self.assertEqual(payload["summary"]["total_runs"], 1)
                self.assertEqual(payload["summary"]["active_runs"], 1)
                self.assertEqual(payload["summary"]["filters"]["template_id"], "react-fastapi-sqlite")
                self.assertEqual(payload["items"][0]["id"], queued_run.id)
                self.assertEqual(payload["items"][0]["latest_attempt"]["status"], "queued")
                self.assertEqual(payload["items"][0]["latest_queue_entry"]["status"], "queued")
                self.assertEqual(payload["items"][0]["ops"]["queue_depth"], 1)
            finally:
                main_module.store = original_store

    def test_list_runs_api_rejects_invalid_timestamp_filter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            store.create_run("habit tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.list_runs(created_after="not-a-timestamp")
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("invalid timestamp filter", str(ctx.exception.detail))
            finally:
                main_module.store = original_store

    def test_attempt_history_api_returns_timeline_queue_and_worker_aggregation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {})
            first_attempt, _first_queue = store.enqueue_run(run.id, requested_phase="P04")
            store.cancel_attempt(run.id, attempt_id=first_attempt.id, reason="reset before retry")
            retry_attempt, _retry_queue = store.retry_run(
                run.id,
                attempt_id=first_attempt.id,
                requested_phase="P05",
                priority=10,
                metadata={"requested_by": "api"},
            )
            store.claim_next_queue_entry(
                "worker-recover",
                lease_expires_at="2026-04-04T08:00:00+00:00",
                metadata={"slot": 2},
            )
            store.recover_stale_attempt(retry_attempt.id)

            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/attempts", route_paths)

                payload = main_module.list_run_attempts(run.id)
                self.assertEqual(payload["summary"]["total_attempts"], 2)
                self.assertEqual(payload["summary"]["active_attempts"], 1)
                self.assertEqual(payload["summary"]["recovered_attempts"], 1)
                self.assertEqual(payload["summary"]["latest_attempt_status"], "recovering")
                self.assertEqual(payload["queue"]["status_counts"]["cancelled"], 1)
                self.assertEqual(payload["queue"]["status_counts"]["queued"], 1)
                self.assertEqual(payload["workers"]["expired_workers"], 1)
                self.assertEqual(payload["items"][0]["status"], "cancelled")
                self.assertEqual(payload["items"][1]["worker_lease"]["status"], "expired")
                self.assertEqual(payload["timeline"][1]["retry_from_attempt_id"], first_attempt.id)
                self.assertEqual(payload["timeline"][1]["worker_id"], "worker-recover")

                run_detail = main_module.get_run(run.id)["item"]
                self.assertIn("ops", run_detail)
                self.assertEqual(run_detail["ops"]["summary"]["total_attempts"], 2)
            finally:
                main_module.store = original_store

    def test_recover_api_recovers_stale_attempt_for_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("stale tracker", {})
            attempt, _queue_entry = store.enqueue_run(run.id, requested_phase="P03")
            store.claim_next_queue_entry(
                "worker-stale",
                lease_expires_at="2026-04-04T08:00:00+00:00",
                metadata={"slot": 1},
            )

            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/recover", route_paths)

                payload = main_module.recover_run(
                    run.id,
                    main_module.RecoverRunRequest(attempt_id=attempt.id, recovery_reason="operator_requested"),
                )["item"]

                self.assertEqual(payload["attempt"]["status"], "recovering")
                self.assertEqual(payload["attempt"]["metadata"]["recovery_reason"], "operator_requested")
                self.assertEqual(payload["queue_entry"]["status"], "queued")
                self.assertEqual(payload["worker_lease"]["status"], "expired")
            finally:
                main_module.store = original_store

    def test_recover_api_rejects_non_stale_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("fresh tracker", {})
            attempt, _queue_entry = store.enqueue_run(run.id, requested_phase="P03")

            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.recover_run(run.id, main_module.RecoverRunRequest(attempt_id=attempt.id))
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("not stale or not recoverable", str(ctx.exception.detail))
            finally:
                main_module.store = original_store


if __name__ == "__main__":
    unittest.main()
