from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class AutomationPolicyApiTests(unittest.TestCase):
    def test_create_run_accepts_execution_mode_and_required_approval_phases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                payload = main_module.create_run(
                    main_module.CreateRunRequest(
                        keyword="habit tracker",
                        constraints={"audience": "solo builders"},
                        execution_mode="semi-auto",
                        required_approval_phases=["P04", "P05"],
                        guardrails={"timeout_seconds": 2400, "max_retry_attempts": 1},
                    )
                )["item"]

                self.assertEqual(payload["keyword"], "habit tracker")
                self.assertEqual(payload["automation"]["mode"], "semi-auto")
                self.assertEqual(payload["automation"]["approval_policy"]["required_phases"], ["P04", "P05"])
                self.assertEqual(payload["automation"]["guardrails"]["timeout_seconds"], 2400)
                self.assertEqual(payload["automation"]["guardrails"]["max_retry_attempts"], 1)
                self.assertEqual(payload["constraints"]["automation"]["mode"], "semi-auto")
            finally:
                main_module.store = original_store

    def test_update_automation_policy_persists_and_is_visible_in_run_detail(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("goal tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/automation-policy", route_paths)

                payload = main_module.update_automation_policy(
                    run.id,
                    main_module.UpdateAutomationPolicyRequest(
                        execution_mode="auto",
                        required_approval_phases=["P05"],
                        guardrails={"usd_budget": 8.5, "degrade_strategy": "phase-safe"},
                        updated_by="api-test",
                    ),
                )["item"]

                self.assertEqual(payload["automation"]["mode"], "auto")
                self.assertEqual(payload["automation"]["approval_policy"]["required_phases"], ["P05"])
                self.assertEqual(payload["automation"]["guardrails"]["usd_budget"], 8.5)
                self.assertEqual(payload["automation"]["guardrails"]["degrade_strategy"], "phase-safe")
                self.assertEqual(payload["run"]["constraints"]["automation"]["updated_by"], "api-test")

                detail = main_module.get_run(run.id)["item"]
                self.assertEqual(detail["automation"]["mode"], "auto")
                self.assertEqual(detail["automation"]["approval_policy"]["required_phases"], ["P05"])
                self.assertEqual(detail["automation"]["guardrails"]["usd_budget"], 8.5)
            finally:
                main_module.store = original_store

    def test_update_automation_policy_rejects_invalid_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.update_automation_policy(
                        run.id,
                        main_module.UpdateAutomationPolicyRequest(execution_mode="hands-off"),
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("unsupported execution mode", str(ctx.exception.detail))
            finally:
                main_module.store = original_store

    def test_update_automation_policy_rejects_invalid_guardrails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {})
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.update_automation_policy(
                        run.id,
                        main_module.UpdateAutomationPolicyRequest(
                            execution_mode="manual",
                            guardrails={"timeout_seconds": -1},
                        ),
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("timeout_seconds must be a positive integer", str(ctx.exception.detail))
            finally:
                main_module.store = original_store

    def test_automation_drive_api_exists_and_returns_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            store.update_run_automation_settings(run.id, execution_mode="manual", updated_by="api-test")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/automation-drive", route_paths)

                payload = main_module.automation_drive_run(
                    run.id,
                    main_module.AutomationDriveRequest(max_steps=5),
                )["item"]

                self.assertEqual(payload["summary"]["overall_action"], "approval_required")
                self.assertEqual(payload["summary"]["executed_steps"], 0)
                self.assertEqual(payload["decisions"][0]["phase"], "P02")
            finally:
                main_module.store = original_store

    def test_artifact_content_api_returns_parsed_automation_audit_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            store.update_run_automation_settings(run.id, execution_mode="manual", updated_by="api-test")
            original_store = main_module.store
            try:
                main_module.store = store
                main_module.automation_drive_run(
                    run.id,
                    main_module.AutomationDriveRequest(max_steps=5),
                )

                payload = main_module.list_artifact_contents(run.id, format_name="json")["items"]
                audit = next(
                    item
                    for item in payload
                    if item["artifact"]["artifact_name"] == "automation-audit-log"
                    and item["artifact"]["phase_name"] == "P01"
                )

                self.assertEqual(audit["content"]["schema"], "automation-audit-log")
                self.assertEqual(audit["content"]["summary"]["overall_action"], "approval_required")
                self.assertEqual(audit["content"]["decisions"][0]["action"], "run_p02")
            finally:
                main_module.store = original_store


if __name__ == "__main__":
    unittest.main()
