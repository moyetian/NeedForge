from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.template_smoke_gate import get_template_smoke_gate_plan, list_template_smoke_gate_plans  # noqa: E402


class TemplateSmokeGatePlanTests(unittest.TestCase):
    def test_smoke_gate_plans_cover_current_and_preview_templates(self) -> None:
        items = list_template_smoke_gate_plans()
        ids = [item.template_id for item in items]

        self.assertIn("react-fastapi-sqlite", ids)
        self.assertIn("nextjs-supabase", ids)

        current = get_template_smoke_gate_plan("react-fastapi-sqlite")
        self.assertIsNotNone(current)
        assert current is not None
        self.assertEqual(current.status, "available")
        self.assertEqual(current.stages[0].baseline_name, "stable-community-baseline")
        self.assertEqual(current.stages[1].baseline_name, "sample-keywords")

        preview = get_template_smoke_gate_plan("nextjs-supabase")
        self.assertIsNotNone(preview)
        assert preview is not None
        self.assertEqual(preview.status, "available")
        self.assertEqual(preview.stages[0].baseline_name, "stable-community-baseline")
        self.assertEqual(preview.stages[1].baseline_name, "nextjs-supabase-preview")
        self.assertTrue(all(stage.status == "available" for stage in preview.stages))
