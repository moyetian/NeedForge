from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.automation_coordinator import build_automation_coordinator_service
from app.p02.service import build_fixture_ingestion_service
from app.p03.service import build_p03_service
from app.p04.service import build_p04_service
from app.p05.service import build_p05_service
from app.store import ControlPlaneStore

ROOT = Path(__file__).resolve().parents[1]


class AutomationCoordinatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def _load_latest_automation_audit(self, run_id: str) -> dict:
        artifacts = [
            artifact
            for artifact in self.store.list_artifacts(run_id)
            if artifact.phase_name == "P01"
            and artifact.artifact_name == "automation-audit-log"
            and artifact.format == "json"
        ]
        self.assertTrue(artifacts, "expected automation-audit-log artifact to be written")
        return json.loads(Path(artifacts[-1].path).read_text(encoding="utf-8"))

    def test_semi_auto_advances_to_p04_and_then_waits_for_selection_approval(self) -> None:
        run = self.store.create_run("habit tracker", {})
        updated = self.store.update_run_automation_settings(
            run.id,
            execution_mode="semi-auto",
            updated_by="test",
        )
        self.assertIsNotNone(updated)

        payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id)

        self.assertEqual(payload["summary"]["overall_action"], "approval_required")
        self.assertEqual(payload["summary"]["final_phase"], "P04")
        self.assertTrue(any(item["action"] == "run_p02" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(any(item["action"] == "run_p03" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(
            any(item["action"] == "generate_opportunity_report" and item["status"] == "executed" for item in payload["decisions"])
        )
        self.assertTrue(
            any(item["action"] == "select_opportunity" and item["status"] == "approval_required" for item in payload["decisions"])
        )

        detail = self.store.get_run_detail(run.id)
        artifact_names = {(artifact.phase_name, artifact.artifact_name) for artifact in detail.artifacts}
        self.assertIn(("P02", "complaint-records"), artifact_names)
        self.assertIn(("P03", "pain-points"), artifact_names)
        self.assertIn(("P04", "opportunity-report"), artifact_names)
        self.assertNotIn(("P04", "selected-opportunity"), artifact_names)

        audit = self._load_latest_automation_audit(run.id)
        self.assertEqual(audit["summary"]["overall_action"], "approval_required")
        self.assertEqual(audit["summary"]["final_phase"], "P04")
        self.assertEqual(audit["decision_counts"]["executed"], 3)
        self.assertEqual(audit["decisions"][-1]["action"], "select_opportunity")
        self.assertEqual(audit["decisions"][-1]["status"], "approval_required")

    def test_auto_mode_advances_run_through_p06(self) -> None:
        run = self.store.create_run("goal tracker", {})
        updated = self.store.update_run_automation_settings(
            run.id,
            execution_mode="auto",
            updated_by="test",
        )
        self.assertIsNotNone(updated)

        payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id)

        self.assertEqual(payload["summary"]["overall_action"], "stopped")
        self.assertEqual(payload["summary"]["final_phase"], "P06")
        self.assertTrue(any(item["action"] == "select_opportunity" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(any(item["action"] == "confirm_scope" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(any(item["action"] == "generate_scaffold" and item["status"] == "executed" for item in payload["decisions"]))

        detail = self.store.get_run_detail(run.id)
        phase_map = {phase.phase_name: phase for phase in detail.phases}
        self.assertEqual(phase_map["P06"].status, "completed")
        artifact_names = {(artifact.phase_name, artifact.artifact_name) for artifact in detail.artifacts}
        self.assertIn(("P04", "selected-opportunity"), artifact_names)
        self.assertIn(("P05", "feature-map"), artifact_names)
        self.assertIn(("P06", "validation-report"), artifact_names)

        audit = self._load_latest_automation_audit(run.id)
        self.assertEqual(audit["summary"]["overall_action"], "stopped")
        self.assertEqual(audit["summary"]["final_phase"], "P06")
        self.assertEqual(audit["decision_counts"]["executed"], 7)
        self.assertEqual(audit["decisions"][-1]["action"], "stop_after_p06")
        self.assertEqual(audit["decisions"][-1]["status"], "stopped")

    def test_guardrail_blocks_when_retry_attempts_exceed_limit(self) -> None:
        run = self.store.create_run("routine tracker", {})
        self.store.update_run_automation_settings(
            run.id,
            execution_mode="auto",
            guardrails={"max_retry_attempts": 0},
            updated_by="test",
        )
        first_attempt, _queue_entry = self.store.enqueue_run(run.id, requested_phase="P03")
        self.store.cancel_attempt(run.id, attempt_id=first_attempt.id, reason="prepare retry limit test")
        self.store.retry_run(run.id, attempt_id=first_attempt.id, requested_phase="P03", priority=5)

        payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id)

        self.assertEqual(payload["summary"]["overall_action"], "guardrail_blocked")
        self.assertIn("max_retry_attempts", payload["summary"]["reason"])
        self.assertEqual(payload["summary"]["executed_steps"], 0)

        audit = self._load_latest_automation_audit(run.id)
        self.assertEqual(audit["summary"]["overall_action"], "guardrail_blocked")
        self.assertEqual(audit["decision_counts"]["guardrail_blocked"], 1)
        self.assertEqual(audit["decisions"][0]["action"], "guardrail:max_retry_attempts")

    def test_live_failure_fallback_is_recorded_in_automation_audit(self) -> None:
        run = self.store.create_run(
            "habit tracker",
            {"live_smoke_plan": {"sources": ["reddit", "hn-algolia"], "limit_per_source": 1}},
        )
        self.store.update_run_automation_settings(
            run.id,
            execution_mode="auto",
            guardrails={"degrade_strategy": "phase-safe"},
            updated_by="test",
        )

        class FailingLiveService:
            async def ingest_live(self, *_args, **_kwargs) -> None:
                raise RuntimeError("synthetic live ingestion failure")

        with patch("app.automation_coordinator.build_live_ingestion_service", return_value=FailingLiveService()):
            payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id, max_steps=1)

        self.assertEqual(payload["summary"]["overall_action"], "max_steps_reached")
        degradation = payload["decisions"][0].get("degradation")
        self.assertIsInstance(degradation, dict)
        self.assertEqual(degradation["from_mode"], "live")
        self.assertEqual(degradation["to_mode"], "fixture")
        self.assertIn("synthetic live ingestion failure", degradation["reason"])

        audit = self._load_latest_automation_audit(run.id)
        self.assertEqual(audit["summary"]["overall_action"], "max_steps_reached")
        self.assertEqual(audit["decisions"][0]["degradation"]["strategy"], "phase-safe")
        self.assertIn("synthetic live ingestion failure", audit["decisions"][0]["degradation"]["reason"])

    def test_auto_mode_can_generate_preview_second_template_scaffold(self) -> None:
        run = self.store.create_run("habit tracker", {"template_id": "nextjs-supabase"})
        import asyncio

        asyncio.run(build_fixture_ingestion_service(ROOT, self.store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, self.store).cluster_run(run.id)
        p04 = build_p04_service(ROOT, self.store)
        p04.judge_run(run.id)
        p04.select_opportunity(run.id, "opp_recovery_first_tracker")
        p05 = build_p05_service(ROOT, self.store)
        p05.generate_scope(run.id)
        p05.confirm_scope(run.id, excluded_feature_ids=[])
        self.store.update_run_automation_settings(
            run.id,
            execution_mode="auto",
            updated_by="test",
        )

        payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id)

        self.assertEqual(payload["summary"]["overall_action"], "stopped")
        self.assertEqual(payload["summary"]["final_phase"], "P06")
        self.assertTrue(any(item["action"] == "generate_scaffold" and item["status"] == "executed" for item in payload["decisions"]))

        audit = self._load_latest_automation_audit(run.id)
        self.assertEqual(audit["summary"]["overall_action"], "stopped")
        self.assertEqual(audit["summary"]["final_phase"], "P06")
        self.assertEqual(audit["decisions"][-1]["action"], "stop_after_p06")

    def test_auto_mode_ignores_stale_p05_p06_artifacts_after_template_change(self) -> None:
        run = self.store.create_run("habit tracker", {})
        import asyncio

        asyncio.run(build_fixture_ingestion_service(ROOT, self.store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, self.store).cluster_run(run.id)
        p04 = build_p04_service(ROOT, self.store)
        p04.judge_run(run.id)
        p04.select_opportunity(run.id, "opp_recovery_first_tracker")
        p05 = build_p05_service(ROOT, self.store)
        p05.generate_scope(run.id)
        p05.confirm_scope(run.id, excluded_feature_ids=["feat_reflection_notes"])
        from app.p06.service import build_p06_service  # noqa: E402

        build_p06_service(ROOT, self.store).generate_scaffold(run.id)
        self.store.update_run_template_selection(run.id, template_id="nextjs-supabase", updated_by="test")
        self.store.update_run_automation_settings(
            run.id,
            execution_mode="auto",
            updated_by="test",
        )

        payload = build_automation_coordinator_service(ROOT, self.store).drive_run(run.id)

        self.assertTrue(any(item["action"] == "generate_scope" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(any(item["action"] == "confirm_scope" and item["status"] == "executed" for item in payload["decisions"]))
        self.assertTrue(any(item["action"] == "generate_scaffold" and item["status"] == "executed" for item in payload["decisions"]))


if __name__ == "__main__":
    unittest.main()
