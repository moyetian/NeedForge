from __future__ import annotations

import asyncio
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
from app.p06.service import build_p06_service  # noqa: E402
from app.p07.service import build_p07_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class ReplayServiceTests(unittest.TestCase):
    def test_p07_rerun_replays_pipeline_to_target_phase(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            source = store.create_run("habit tracker", {})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(source.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(source.id)
            p04 = build_p04_service(ROOT, store)
            p04.judge_run(source.id)
            p04.select_opportunity(source.id, "opp_recovery_first_tracker")
            p05 = build_p05_service(ROOT, store)
            p05.generate_scope(source.id)
            p05.confirm_scope(source.id, excluded_feature_ids=["feat_reflection_notes"])
            build_p06_service(ROOT, store).generate_scaffold(source.id)

            rerun = build_p07_service(ROOT, store).rerun(source.id, target_phase="P05")

            self.assertNotEqual(rerun["run"]["id"], source.id)
            self.assertEqual(rerun["attempt"]["status"], "completed")
            self.assertEqual(rerun["attempt"]["trigger"], "rerun")
            self.assertEqual(rerun["attempt"]["requested_phase"], "P05")
            self.assertEqual(rerun["attempt"]["metadata"]["source_run_id"], source.id)
            phase_statuses = {phase["phase_name"]: phase["status"] for phase in rerun["phases"]}
            self.assertEqual(phase_statuses["P05"], "completed")
            self.assertEqual(phase_statuses["P06"], "pending")
            decisions = [decision for decision in rerun["decisions"] if decision["phase_name"] in {"P04", "P05"}]
            decision_keys = {decision["decision_key"] for decision in decisions}
            self.assertIn("selected-opportunity-id", decision_keys)
            self.assertIn("excluded-feature-ids", decision_keys)
            self.assertEqual(len(store.list_run_attempts(rerun["run"]["id"])), 1)

    def test_p07_rerun_caps_target_phase_to_p05_when_template_changed_after_scaffold(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            source = store.create_run("habit tracker", {})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(source.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(source.id)
            p04 = build_p04_service(ROOT, store)
            p04.judge_run(source.id)
            p04.select_opportunity(source.id, "opp_recovery_first_tracker")
            p05 = build_p05_service(ROOT, store)
            p05.generate_scope(source.id)
            p05.confirm_scope(source.id, excluded_feature_ids=["feat_reflection_notes"])
            build_p06_service(ROOT, store).generate_scaffold(source.id)
            store.update_run_template_selection(source.id, template_id="nextjs-supabase", updated_by="rerun-test")

            rerun = build_p07_service(ROOT, store).rerun(source.id, target_phase="P06")

            self.assertEqual(rerun["attempt"]["requested_phase"], "P05")
            self.assertEqual(rerun["attempt"]["metadata"]["target_phase"], "P05")
            self.assertEqual(rerun["attempt"]["metadata"]["template_reconciliation"]["required_phase"], "P05")
            decisions = [decision for decision in rerun["decisions"] if decision["phase_name"] == "P05"]
            excluded = next(
                (decision for decision in decisions if decision["decision_key"] == "excluded-feature-ids"),
                None,
            )
            self.assertIsNotNone(excluded)
            assert excluded is not None
            self.assertEqual(excluded["decision_value"], "")
