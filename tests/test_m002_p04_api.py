from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class TemplateRegistryApiTests(unittest.TestCase):
    def test_template_registry_api_lists_templates_and_summary(self) -> None:
        route_paths = {route.path for route in main_module.app.routes}
        self.assertIn("/api/templates", route_paths)
        self.assertIn("/api/templates/{template_id}", route_paths)

        payload = main_module.list_templates()
        self.assertEqual(payload["summary"]["schema"], "template-registry")
        self.assertEqual(payload["summary"]["schema_version"], "1.0.0")
        self.assertEqual(payload["summary"]["default_template_id"], "react-fastapi-sqlite")
        self.assertGreaterEqual(payload["summary"]["total_templates"], 2)
        self.assertTrue(any(item["template_id"] == "nextjs-supabase" for item in payload["items"]))

        detail = main_module.get_template("nextjs-supabase")["item"]
        self.assertEqual(detail["generation_status"], "available")
        self.assertEqual(detail["capability_schema_name"], "template-capability")

    def test_create_run_rejects_unknown_template(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.create_run(
                        main_module.CreateRunRequest(
                            keyword="habit tracker",
                            constraints={"template_id": "unknown-template"},
                        )
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("unsupported template_id", str(ctx.exception.detail))
            finally:
                main_module.store = original_store

    def test_create_run_accepts_registered_preview_template(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                payload = main_module.create_run(
                    main_module.CreateRunRequest(
                        keyword="focus timer",
                        constraints={"template_id": "nextjs-supabase"},
                    )
                )["item"]
                self.assertEqual(payload["constraints"]["template_id"], "nextjs-supabase")
            finally:
                main_module.store = original_store

    def test_update_run_template_changes_template_before_p05(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/template", route_paths)

                payload = main_module.update_run_template(
                    run.id,
                    main_module.UpdateRunTemplateRequest(
                        template_id="nextjs-supabase",
                        updated_by="api-test",
                    ),
                )["item"]

                self.assertTrue(payload["changed"])
                self.assertEqual(payload["run"]["constraints"]["template_id"], "nextjs-supabase")
                self.assertEqual(payload["template"]["template_id"], "nextjs-supabase")

                detail = main_module.get_run(run.id)["item"]
                self.assertEqual(detail["run"]["constraints"]["template_id"], "nextjs-supabase")
                self.assertEqual(
                    detail["events"][-1]["event_type"],
                    "template-selection-updated",
                )
            finally:
                main_module.store = original_store

    def test_update_run_template_rolls_back_after_p05_artifacts_exist(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
            store.transition_run(run.id, status="completed", current_phase="P06", message="ready")
            store.save_artifact(
                run.id,
                phase_name="P05",
                artifact_name="feature-map",
                format_name="json",
                content={"schema": "feature-map"},
            )
            original_store = main_module.store
            try:
                main_module.store = store
                payload = main_module.update_run_template(
                    run.id,
                    main_module.UpdateRunTemplateRequest(template_id="nextjs-supabase", updated_by="api-test"),
                )["item"]
                self.assertTrue(payload["changed"])
                self.assertEqual(payload["run"]["current_phase"], "P04")
                self.assertEqual(payload["run"]["status"], "pending")
                reconciliation = payload["run"]["constraints"]["template_reconciliation"]
                self.assertEqual(reconciliation["status"], "pending")
                self.assertEqual(reconciliation["required_phase"], "P05")
            finally:
                main_module.store = original_store

    def test_update_run_template_rejects_change_with_active_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
            store.enqueue_run(run.id, requested_phase="P03")
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.update_run_template(
                        run.id,
                        main_module.UpdateRunTemplateRequest(template_id="nextjs-supabase"),
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("active attempts", str(ctx.exception.detail))
            finally:
                main_module.store = original_store
