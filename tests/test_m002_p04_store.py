from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.store import ControlPlaneStore  # noqa: E402


class TemplateSelectionStoreTests(unittest.TestCase):
    def test_update_run_template_selection_persists_constraints_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run(
                "habit tracker",
                {"template_id": "react-fastapi-sqlite", "audience": "solo builders"},
            )

            updated = store.update_run_template_selection(
                run.id,
                template_id="nextjs-supabase",
                updated_by="store-test",
            )

            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertEqual(updated.constraints["template_id"], "nextjs-supabase")
            self.assertEqual(updated.constraints["audience"], "solo builders")
            history = updated.constraints["template_history"]
            self.assertEqual(history[-1]["template_id"], "nextjs-supabase")
            self.assertEqual(history[-1]["previous_template_id"], "react-fastapi-sqlite")
            self.assertEqual(history[-1]["updated_by"], "store-test")
            reconciliation = updated.constraints["template_reconciliation"]
            self.assertEqual(reconciliation["status"], "pending")
            self.assertEqual(reconciliation["required_phase"], "P05")
            self.assertEqual(reconciliation["resume_from_phase"], "P04")

    def test_update_run_template_selection_rolls_back_run_after_p05(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
            store.transition_run(run.id, status="completed", current_phase="P06", message="scaffold ready")
            store.set_phase_status(run.id, phase_name="P05", status="completed", detail={"template_id": "react-fastapi-sqlite"})
            store.set_phase_status(run.id, phase_name="P06", status="completed", detail={"template_id": "react-fastapi-sqlite"})

            updated = store.update_run_template_selection(
                run.id,
                template_id="nextjs-supabase",
                updated_by="store-test",
            )

            self.assertIsNotNone(updated)
            assert updated is not None
            self.assertEqual(updated.current_phase, "P04")
            self.assertEqual(updated.status, "pending")
            phase_map = {phase.phase_name: phase for phase in store.get_run_detail(run.id).phases}
            self.assertEqual(phase_map["P05"].status, "pending")
            self.assertEqual(phase_map["P06"].status, "pending")
