from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_fixture_ingestion_service  # noqa: E402
from app.p03.service import build_p03_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class PainClusteringServiceTests(unittest.TestCase):
    def test_p03_clusters_fixture_complaints_into_stable_pain_points(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"audience": "solo builders"})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))

            detail = build_p03_service(ROOT, store).cluster_run(run.id)

            self.assertEqual(detail["run"]["status"], "running")
            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P03"], "completed")

            artifact_path = root / "data" / "runs" / run.id / "artifacts" / "P03" / "pain-points.json"
            self.assertTrue(artifact_path.exists())

            payload = json.loads(artifact_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "pain-points")
            self.assertEqual(payload["schema_version"], "1.1.0")
            cluster_ids = [cluster["cluster_id"] for cluster in payload["clusters"]]
            self.assertEqual(
                cluster_ids,
                [
                    "cluster_recovery_friction",
                    "cluster_fast_capture_friction",
                    "cluster_low_noise_simplicity",
                ],
            )

            cluster_counts = {cluster["cluster_id"]: cluster["complaint_count"] for cluster in payload["clusters"]}
            self.assertEqual(cluster_counts["cluster_recovery_friction"], 4)
            self.assertEqual(cluster_counts["cluster_fast_capture_friction"], 3)
            self.assertEqual(cluster_counts["cluster_low_noise_simplicity"], 2)

            recovery_cluster = payload["clusters"][0]
            self.assertEqual(recovery_cluster["severity"], "high")
            self.assertGreaterEqual(len(recovery_cluster["evidence_ids"]), 4)
            self.assertEqual(recovery_cluster["title_localized"]["zh"], "恢复友好型追踪")
            self.assertEqual(recovery_cluster["summary_localized"]["en"], recovery_cluster["summary"])

    def test_p03_reuses_existing_evidence_on_repeat_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=2))
            service = build_p03_service(ROOT, store)

            first_detail = service.cluster_run(run.id)
            first_evidence_count = len(first_detail["evidences"])
            second_detail = service.cluster_run(run.id)
            second_evidence_count = len(second_detail["evidences"])

            self.assertEqual(first_evidence_count, second_evidence_count)
