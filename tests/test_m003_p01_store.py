from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.store import ControlPlaneStore


class CollaborationReviewStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_create_run_review_persists_and_surfaces_in_run_detail(self) -> None:
        run = self.store.create_run(keyword="habit tracker")
        self.store.save_artifact(
            run.id,
            phase_name="P05",
            artifact_name="feature-map",
            format_name="json",
            content={"schema": "feature-map"},
        )

        review = self.store.create_run_review(
            run.id,
            review_type="risk",
            status="open",
            summary="P05 feature scope may still be too broad.",
            detail="Need a second pass on unsupported reminder behavior before promotion.",
            author="store-test",
            phase_name="P05",
            artifact_name="feature-map",
            artifact_format="json",
        )

        self.assertEqual(review.run_id, run.id)
        self.assertEqual(review.review_type, "risk")
        self.assertEqual(review.status, "open")
        self.assertEqual(review.phase_name, "P05")
        self.assertEqual(review.artifact_name, "feature-map")

        listed = self.store.list_run_reviews(run.id)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].id, review.id)

        detail = self.store.get_run_detail(run.id)
        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(len(detail.reviews), 1)
        self.assertEqual(detail.reviews[0].summary, "P05 feature scope may still be too broad.")
