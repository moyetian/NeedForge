from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import app.main as main_module
from app.store import ControlPlaneStore


class CollaborationReviewApiTests(unittest.TestCase):
    def test_review_api_creates_entries_and_returns_run_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            store.save_artifact(
                run.id,
                phase_name="P05",
                artifact_name="prd",
                format_name="json",
                content={"schema": "prd"},
            )
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/reviews", route_paths)

                payload = main_module.create_run_review(
                    run.id,
                    main_module.CreateReviewRequest(
                        review_type="question",
                        status="open",
                        summary="Does the PRD still need a narrower non-goals section?",
                        detail="The generated document still mentions reminders as future work.",
                        author="api-test",
                        phase_name="P05",
                        artifact_name="prd",
                        artifact_format="json",
                    ),
                )["item"]

                self.assertEqual(payload["review_type"], "question")
                self.assertEqual(payload["artifact_name"], "prd")

                listing = main_module.list_run_reviews(run.id)
                self.assertEqual(listing["summary"]["total_reviews"], 1)
                self.assertEqual(listing["summary"]["artifact_scoped_reviews"], 1)

                detail = main_module.get_run(run.id)["item"]
                self.assertEqual(len(detail["reviews"]), 1)
                self.assertEqual(detail["reviews"][0]["author"], "api-test")
            finally:
                main_module.store = original_store

    def test_review_api_rejects_unknown_artifact_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.create_run_review(
                        run.id,
                        main_module.CreateReviewRequest(
                            review_type="note",
                            status="open",
                            summary="Missing artifact target should fail validation.",
                            phase_name="P05",
                            artifact_name="feature-map",
                            artifact_format="json",
                        ),
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("artifact target does not belong", str(ctx.exception.detail))
            finally:
                main_module.store = original_store
