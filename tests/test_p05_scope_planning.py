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
from app.p05.service import build_p05_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class ScopePlanningServiceTests(unittest.TestCase):
    def _seed_to_p04(self, root: Path) -> tuple[ControlPlaneStore, str]:
        store = ControlPlaneStore(root / "test.db")
        run = store.create_run("habit tracker", {"audience": "solo builders"})
        asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, store).cluster_run(run.id)
        p04 = build_p04_service(ROOT, store)
        p04.judge_run(run.id)
        p04.select_opportunity(run.id, "opp_recovery_first_tracker")
        return store, run.id

    def test_p05_generate_scope_creates_prd_and_feature_map(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p04(root)
            service = build_p05_service(ROOT, store)

            detail = service.generate_scope(run_id)

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P05"], "running")

            feature_map_path = root / "data" / "runs" / run_id / "artifacts" / "P05" / "feature-map.json"
            prd_path = root / "data" / "runs" / run_id / "artifacts" / "P05" / "prd.json"
            self.assertTrue(feature_map_path.exists())
            self.assertTrue(prd_path.exists())

            feature_map = json.loads(feature_map_path.read_text(encoding="utf-8"))
            prd = json.loads(prd_path.read_text(encoding="utf-8"))
            self.assertEqual(feature_map["schema"], "feature-map")
            self.assertEqual(prd["schema"], "prd")
            self.assertEqual(feature_map["schema_version"], "1.2.0")
            self.assertEqual(prd["schema_version"], "1.2.0")
            self.assertEqual(feature_map["scope_status"], "awaiting_confirmation")
            self.assertEqual(feature_map["template"]["template_id"], "react-fastapi-sqlite")
            self.assertEqual(prd["template"]["template_id"], "react-fastapi-sqlite")
            blocked_ids = [feature["feature_id"] for feature in feature_map["features"] if feature["status"] == "blocked"]
            self.assertEqual(blocked_ids, ["feat_ai_coach"])
            self.assertEqual(feature_map["features"][0]["name_localized"]["zh"], "追踪项管理")
            self.assertEqual(prd["document"]["product_name_localized"]["zh"], "恢复优先型习惯追踪器")

    def test_p05_confirm_scope_excludes_requested_feature_and_completes_phase(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p04(root)
            service = build_p05_service(ROOT, store)
            service.generate_scope(run_id)

            detail = service.confirm_scope(run_id, excluded_feature_ids=["feat_reflection_notes"])

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P05"], "completed")

            feature_map_path = root / "data" / "runs" / run_id / "artifacts" / "P05" / "feature-map.json"
            feature_map = json.loads(feature_map_path.read_text(encoding="utf-8"))
            self.assertEqual(feature_map["scope_status"], "confirmed")
            self.assertEqual(feature_map["excluded_feature_ids"], ["feat_reflection_notes"])
            included_ids = [feature["feature_id"] for feature in feature_map["features"] if feature["status"] == "included"]
            self.assertNotIn("feat_reflection_notes", included_ids)
            self.assertEqual(len([decision for decision in detail["decisions"] if decision["phase_name"] == "P05"]), 1)

    def test_p05_confirm_scope_rejects_unknown_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p04(root)
            service = build_p05_service(ROOT, store)
            service.generate_scope(run_id)

            with self.assertRaises(ValueError):
                service.confirm_scope(run_id, excluded_feature_ids=["feat_unknown"])

    def test_p05_prd_uses_keyword_specific_product_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("goal tracker", {"audience": "solo builders"})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(run.id)
            p04 = build_p04_service(ROOT, store)
            p04.judge_run(run.id)
            p04.select_opportunity(run.id, "opp_minimalist_tracker")

            detail = build_p05_service(ROOT, store).generate_scope(run.id)

            self.assertEqual(detail["run"]["current_phase"], "P05")
            prd_path = root / "data" / "runs" / run.id / "artifacts" / "P05" / "prd.json"
            prd = json.loads(prd_path.read_text(encoding="utf-8"))
            self.assertEqual(prd["document"]["product_name"], "Minimalist Goal Tracker")
            self.assertEqual(prd["document"]["product_name_localized"]["zh"], "极简目标追踪器")
            self.assertIn("goal tracker", prd["document"]["target_user"].lower())
            self.assertIn("目标追踪器", prd["document"]["target_user_localized"]["zh"])

    def test_p05_generate_scope_supports_preview_second_template_scope(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run(
                "habit tracker",
                {"audience": "solo builders", "template_id": "nextjs-supabase"},
            )
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(run.id)
            p04 = build_p04_service(ROOT, store)
            p04.judge_run(run.id)
            p04.select_opportunity(run.id, "opp_recovery_first_tracker")

            build_p05_service(ROOT, store).generate_scope(run.id)

            feature_map_path = root / "data" / "runs" / run.id / "artifacts" / "P05" / "feature-map.json"
            feature_map = json.loads(feature_map_path.read_text(encoding="utf-8"))
            self.assertEqual(feature_map["template"]["template_id"], "nextjs-supabase")
            self.assertEqual(feature_map["template"]["generation_status"], "available")
            self.assertEqual(feature_map["compatibility_summary"]["supported_count"], 3)
            self.assertEqual(feature_map["compatibility_summary"]["blocked_count"], 3)
            supported_ids = [feature["feature_id"] for feature in feature_map["features"] if feature["status"] == "included"]
            self.assertEqual(
                supported_ids,
                ["feat_habit_management", "feat_daily_checkin", "feat_recovery_flow"],
            )
            blocked_reasons = [feature["blocked_reason"] for feature in feature_map["features"] if feature["blocked_reason"]]
            self.assertTrue(
                any("declared as `planned`" in reason or "reminder delivery" in reason.lower() for reason in blocked_reasons)
            )
