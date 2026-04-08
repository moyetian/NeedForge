from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.automation import build_automation_constraints, resolve_automation_settings
from app.store import ControlPlaneStore


class AutomationModelTests(unittest.TestCase):
    def test_resolve_automation_settings_defaults_to_manual_policy(self) -> None:
        payload = resolve_automation_settings({}, current_phase="P03")

        self.assertEqual(payload["mode"], "manual")
        self.assertEqual(payload["approval_policy"]["required_phases"], ["P02", "P03", "P04", "P05", "P06", "P07"])
        self.assertEqual(payload["guardrails"]["llm_token_budget"], 250000)
        self.assertEqual(payload["guardrails"]["timeout_seconds"], 7200)
        self.assertEqual(payload["guardrails"]["degrade_strategy"], "strict")
        self.assertTrue(payload["current_phase_requires_approval"])
        self.assertEqual(payload["current_phase_action"], "approval_required")

    def test_build_automation_constraints_applies_mode_defaults_and_preserves_existing_data(self) -> None:
        constraints = build_automation_constraints(
            {"audience": "solo builders"},
            execution_mode="semi-auto",
            updated_by="tester",
            updated_at="2026-04-04T00:00:00+00:00",
        )

        self.assertEqual(constraints["audience"], "solo builders")
        self.assertEqual(constraints["automation"]["mode"], "semi-auto")
        self.assertEqual(constraints["automation"]["required_approval_phases"], ["P04", "P05"])
        self.assertEqual(constraints["automation"]["guardrails"]["llm_token_budget"], 180000)
        self.assertEqual(constraints["automation"]["guardrails"]["degrade_strategy"], "phase-safe")
        self.assertEqual(constraints["automation"]["updated_by"], "tester")

    def test_store_updates_run_automation_settings(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})

            updated = store.update_run_automation_settings(
                run.id,
                execution_mode="auto",
                required_approval_phases=["P05"],
                guardrails={"max_retry_attempts": 3, "timeout_seconds": 1800},
                updated_by="tester",
            )

            self.assertIsNotNone(updated)
            assert updated is not None
            resolved = resolve_automation_settings(updated.constraints, current_phase=updated.current_phase)
            self.assertEqual(resolved["mode"], "auto")
            self.assertEqual(resolved["approval_policy"]["required_phases"], ["P05"])
            self.assertEqual(resolved["guardrails"]["max_retry_attempts"], 3)
            self.assertEqual(resolved["guardrails"]["timeout_seconds"], 1800)
            self.assertTrue(resolved["approval_policy"]["is_custom"])


if __name__ == "__main__":
    unittest.main()
