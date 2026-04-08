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
from app.p04.service import build_p04_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class NeedsJudgeServiceTests(unittest.TestCase):
    def _seed_to_p03(self, root: Path) -> tuple[ControlPlaneStore, str]:
        store = ControlPlaneStore(root / "test.db")
        run = store.create_run("habit tracker", {"audience": "solo builders"})
        asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, store).cluster_run(run.id)
        return store, run.id

    def test_p04_judge_creates_opportunity_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p03(root)
            service = build_p04_service(ROOT, store)

            detail = service.judge_run(run_id)

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P04"], "running")

            report_path = root / "data" / "runs" / run_id / "artifacts" / "P04" / "opportunity-report.json"
            self.assertTrue(report_path.exists())

            payload = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "opportunity-report")
            self.assertEqual(payload["schema_version"], "1.1.0")
            self.assertEqual(
                payload["top_opportunity_ids"],
                [
                    "opp_recovery_first_tracker",
                    "opp_ten_second_logging",
                    "opp_minimalist_tracker",
                ],
            )
            self.assertEqual(len(payload["opportunities"]), 3)
            self.assertTrue(payload["awaiting_selection"])
            self.assertEqual(payload["opportunities"][0]["title_localized"]["zh"], "恢复优先型习惯追踪器")
            self.assertTrue(payload["opportunities"][0]["advocate"]["reasons_localized"])

    def test_p04_selection_persists_decision_and_completes_phase(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p03(root)
            service = build_p04_service(ROOT, store)
            service.judge_run(run_id)

            detail = service.select_opportunity(
                run_id,
                opportunity_id="opp_recovery_first_tracker",
                rationale="Recovery-first is the strongest fit for the current evidence set.",
            )

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P04"], "completed")

            selection_path = root / "data" / "runs" / run_id / "artifacts" / "P04" / "selected-opportunity.json"
            self.assertTrue(selection_path.exists())

            payload = json.loads(selection_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "selected-opportunity")
            self.assertEqual(payload["schema_version"], "1.1.0")
            self.assertEqual(payload["selected_opportunity"]["opportunity_id"], "opp_recovery_first_tracker")
            self.assertEqual(payload["rationale_localized"]["en"], payload["rationale"])
            self.assertEqual(len(detail["decisions"]), 1)

    def test_p04_selection_rejects_unknown_opportunity_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p03(root)
            service = build_p04_service(ROOT, store)
            service.judge_run(run_id)

            with self.assertRaises(ValueError):
                service.select_opportunity(run_id, opportunity_id="opp_unknown")

    def test_p04_uses_keyword_specific_opportunity_titles_for_sample_keywords(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {"audience": "solo builders"})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(run.id)

            detail = build_p04_service(ROOT, store).judge_run(run.id)

            report_path = root / "data" / "runs" / run.id / "artifacts" / "P04" / "opportunity-report.json"
            payload = json.loads(report_path.read_text(encoding="utf-8"))

            self.assertEqual(detail["run"]["current_phase"], "P04")
            self.assertEqual(payload["top_opportunity_ids"][0], "opp_ten_second_logging")
            self.assertEqual(payload["opportunities"][0]["title"], "Ten-Second Routine Tracker")
            self.assertEqual(payload["opportunities"][0]["title_localized"]["zh"], "十秒记录型日常追踪器")
