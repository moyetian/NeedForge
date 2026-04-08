from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.template_registry import (  # noqa: E402
    DEFAULT_TEMPLATE_ID,
    get_template_definition,
    list_template_definitions,
    resolve_template_capability,
)


class TemplateRegistryTests(unittest.TestCase):
    def test_registry_lists_default_and_planned_templates(self) -> None:
        items = list_template_definitions()
        ids = [item.template_id for item in items]

        self.assertIn(DEFAULT_TEMPLATE_ID, ids)
        self.assertIn("nextjs-supabase", ids)
        default_template = get_template_definition(DEFAULT_TEMPLATE_ID)
        self.assertIsNotNone(default_template)
        assert default_template is not None
        self.assertEqual(default_template.generation_status, "available")
        self.assertEqual(default_template.capability_summary()["supported"], 8)

        planned_template = get_template_definition("nextjs-supabase")
        self.assertIsNotNone(planned_template)
        assert planned_template is not None
        self.assertEqual(planned_template.lifecycle, "planned")
        self.assertEqual(planned_template.generation_status, "available")
        self.assertGreater(planned_template.capability_summary()["supported"], 0)
        self.assertGreater(planned_template.capability_summary()["planned"], 0)

    def test_registry_resolves_capability_support_and_preview_guardrails(self) -> None:
        default_resolution = resolve_template_capability(DEFAULT_TEMPLATE_ID, "crud")
        self.assertTrue(default_resolution.supported)
        self.assertIsNone(default_resolution.reason)

        preview_resolution = resolve_template_capability("nextjs-supabase", "crud")
        self.assertTrue(preview_resolution.supported)
        self.assertIsNone(preview_resolution.reason)

        planned_resolution = resolve_template_capability("nextjs-supabase", "notes")
        self.assertFalse(planned_resolution.supported)
        self.assertIn("declared as `planned`", planned_resolution.reason or "")

        unknown_resolution = resolve_template_capability("unknown-template", "crud")
        self.assertFalse(unknown_resolution.supported)
        self.assertIn("not registered", unknown_resolution.reason or "")
