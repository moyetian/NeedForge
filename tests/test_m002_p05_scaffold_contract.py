from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.template_scaffold import get_template_scaffold_contract, list_template_scaffold_contracts  # noqa: E402


class TemplateScaffoldContractTests(unittest.TestCase):
    def test_scaffold_contracts_define_current_and_preview_template_layouts(self) -> None:
        items = list_template_scaffold_contracts()
        ids = [item.template_id for item in items]

        self.assertIn("react-fastapi-sqlite", ids)
        self.assertIn("nextjs-supabase", ids)

        current = get_template_scaffold_contract("react-fastapi-sqlite")
        self.assertIsNotNone(current)
        assert current is not None
        self.assertEqual(current.status, "available")
        self.assertIn("backend/app/main.py", current.required_paths)
        self.assertIn("template_id", current.manifest_fields)

        preview = get_template_scaffold_contract("nextjs-supabase")
        self.assertIsNotNone(preview)
        assert preview is not None
        self.assertEqual(preview.status, "available")
        self.assertIn("frontend/app/layout.tsx", preview.required_paths)
        self.assertIn("frontend/components/tracker-shell.tsx", preview.required_paths)
        self.assertIn("supabase/config.toml", preview.required_paths)
