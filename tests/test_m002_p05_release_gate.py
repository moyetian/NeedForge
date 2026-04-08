from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.release_gate import TemplateReleaseGateService  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class TemplateReleaseGateServiceTests(unittest.TestCase):
    def _write_report(self, root: Path, relative_path: str, payload: dict) -> None:
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def test_release_gate_reports_current_template_baselines_and_preview_template_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            self._write_report(
                root,
                "research/p02-live-smoke-stable-community-baseline.json",
                {
                    "plan_name": "stable-community-baseline",
                    "overall_status": "passed",
                    "summary": {"total_runs": 2, "passed_runs": 2, "failed_runs": 0},
                    "notes": ["stable community baseline is green"],
                },
            )
            self._write_report(
                root,
                "research/p07-runtime-smoke-batch.json",
                {
                    "selection": {"regression_set": "sample-keywords"},
                    "overall_status": "passed",
                    "summary": {"total_runs": 3, "passed_runs": 3, "failed_runs": 0},
                    "notes": ["runtime smoke baseline is green"],
                },
            )
            self._write_report(
                root,
                "research/p07-runtime-smoke-nextjs-supabase-preview.json",
                {
                    "selection": {"regression_set": "nextjs-supabase-preview"},
                    "overall_status": "passed",
                    "summary": {"total_runs": 2, "passed_runs": 2, "failed_runs": 0},
                    "notes": ["preview runtime smoke baseline is green"],
                },
            )

            service = TemplateReleaseGateService(store)
            default_gate = service.get_release_gate("react-fastapi-sqlite")
            preview_gate = service.get_release_gate("nextjs-supabase")
            items = service.list_release_gates()

            self.assertEqual(default_gate["overall_status"], "passed")
            self.assertEqual(default_gate["passed_gate_count"], 2)
            self.assertEqual(default_gate["stages"][0]["baseline_name"], "stable-community-baseline")
            self.assertEqual(default_gate["stages"][1]["baseline_name"], "sample-keywords")
            self.assertEqual(preview_gate["overall_status"], "passed")
            self.assertEqual(preview_gate["passed_gate_count"], 2)
            self.assertEqual(preview_gate["stages"][0]["baseline_name"], "stable-community-baseline")
            self.assertEqual(preview_gate["stages"][1]["baseline_name"], "nextjs-supabase-preview")
            self.assertEqual(len(items), 2)

    def test_release_gate_marks_missing_or_mismatched_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            self._write_report(
                root,
                "research/p07-runtime-smoke-batch.json",
                {
                    "selection": {"regression_set": "runtime-smoke-samples"},
                    "overall_status": "failed",
                    "summary": {"total_runs": 2, "passed_runs": 1, "failed_runs": 1},
                },
            )

            gate = TemplateReleaseGateService(store).get_release_gate("react-fastapi-sqlite")

            self.assertEqual(gate["overall_status"], "mismatch")
            self.assertEqual(gate["stages"][0]["status"], "missing")
            self.assertEqual(gate["stages"][1]["status"], "mismatch")
