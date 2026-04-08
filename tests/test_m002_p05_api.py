from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class TemplateReleaseGateApiTests(unittest.TestCase):
    def _write_report(self, root: Path, relative_path: str, payload: dict) -> None:
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def test_release_gate_api_lists_templates_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            self._write_report(
                root,
                "research/p02-live-smoke-stable-community-baseline.json",
                {"plan_name": "stable-community-baseline", "overall_status": "passed", "summary": {"total_runs": 2}},
            )
            self._write_report(
                root,
                "research/p07-runtime-smoke-batch.json",
                {"selection": {"regression_set": "sample-keywords"}, "overall_status": "passed", "summary": {"total_runs": 3}},
            )
            self._write_report(
                root,
                "research/p07-runtime-smoke-nextjs-supabase-preview.json",
                {"selection": {"regression_set": "nextjs-supabase-preview"}, "overall_status": "passed", "summary": {"total_runs": 2}},
            )
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/release-gates", route_paths)
                self.assertIn("/api/release-gates/{template_id}", route_paths)

                payload = main_module.list_release_gates()
                self.assertEqual(payload["summary"]["schema"], "template-release-gate")
                self.assertEqual(payload["summary"]["schema_version"], "1.0.0")
                self.assertEqual(payload["summary"]["passed_templates"], 2)
                self.assertEqual(payload["summary"]["planned_templates"], 0)

                detail = main_module.get_release_gate("nextjs-supabase")["item"]
                self.assertEqual(detail["overall_status"], "passed")
                self.assertEqual(detail["template"]["template_id"], "nextjs-supabase")
            finally:
                main_module.store = original_store

    def test_scaffold_contract_api_lists_and_returns_template_contracts(self) -> None:
        route_paths = {route.path for route in main_module.app.routes}
        self.assertIn("/api/scaffold-contracts", route_paths)
        self.assertIn("/api/templates/{template_id}/scaffold-contract", route_paths)

        payload = main_module.list_scaffold_contracts()
        self.assertEqual(payload["summary"]["schema"], "template-scaffold-contract")
        self.assertEqual(payload["summary"]["schema_version"], "1.0.0")
        self.assertEqual(payload["summary"]["available_contracts"], 2)
        self.assertEqual(payload["summary"]["planned_contracts"], 0)

        detail = main_module.get_scaffold_contract("nextjs-supabase")["item"]
        self.assertEqual(detail["status"], "available")
        self.assertIn("frontend/app/layout.tsx", detail["required_paths"])

    def test_smoke_gate_api_lists_and_returns_template_gate_plans(self) -> None:
        route_paths = {route.path for route in main_module.app.routes}
        self.assertIn("/api/smoke-gates", route_paths)
        self.assertIn("/api/templates/{template_id}/smoke-gate", route_paths)

        payload = main_module.list_smoke_gates()
        self.assertEqual(payload["summary"]["schema"], "template-smoke-gate")
        self.assertEqual(payload["summary"]["schema_version"], "1.0.0")
        self.assertEqual(payload["summary"]["available_gate_plans"], 2)
        self.assertEqual(payload["summary"]["planned_gate_plans"], 0)

        detail = main_module.get_smoke_gate("nextjs-supabase")["item"]
        self.assertEqual(detail["status"], "available")
        self.assertEqual(detail["stages"][0]["baseline_name"], "stable-community-baseline")
