from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_fixture_ingestion_service  # noqa: E402
from app.p03.service import build_p03_service  # noqa: E402
from app.p04.service import build_p04_service  # noqa: E402
from app.p05.service import build_p05_service  # noqa: E402
from app.p06.service import build_p06_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class ScaffoldBuilderServiceTests(unittest.TestCase):
    def _seed_to_p05(self, root: Path, *, template_id: str = "react-fastapi-sqlite") -> tuple[ControlPlaneStore, str]:
        store = ControlPlaneStore(root / "test.db")
        run = store.create_run("habit tracker", {"template_id": template_id})
        asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, store).cluster_run(run.id)
        p04 = build_p04_service(ROOT, store)
        p04.judge_run(run.id)
        p04.select_opportunity(run.id, "opp_recovery_first_tracker")
        p05 = build_p05_service(ROOT, store)
        p05.generate_scope(run.id)
        exclusions = ["feat_reflection_notes"] if template_id == "react-fastapi-sqlite" else []
        p05.confirm_scope(run.id, excluded_feature_ids=exclusions)
        return store, run.id

    def test_p06_generates_output_app_and_validation_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p05(root)
            service = build_p06_service(ROOT, store)

            detail = service.generate_scaffold(run_id)

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P06"], "completed")

            output_root = root / "data" / "runs" / run_id / "output" / "app"
            self.assertTrue((output_root / "app-manifest.json").exists())
            self.assertTrue((output_root / "backend" / "app" / "main.py").exists())
            self.assertTrue((output_root / "frontend" / "src" / "App.tsx").exists())

            validation_path = root / "data" / "runs" / run_id / "artifacts" / "P06" / "validation-report.json"
            self.assertTrue(validation_path.exists())
            payload = json.loads(validation_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "validation-report")
            self.assertEqual(payload["schema_version"], "1.1.0")
            passed = {item["name"]: item["status"] for item in payload["checks"]}
            self.assertEqual(passed["required-files-present"], "passed")
            self.assertEqual(passed["backend-python-compile"], "passed")
            self.assertEqual(payload["checks"][0]["name_localized"]["zh"], "必要文件存在")

            manifest_path = output_root / "app-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["template_id"], "react-fastapi-sqlite")
            self.assertEqual(manifest["scaffold_contract_id"], "react-fastapi-sqlite@1.0.0")
            self.assertEqual(manifest["product_name_localized"]["zh"], "恢复优先型习惯追踪器")

    def test_p06_uses_keyword_aware_scaffold_labels_for_goal_tracker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("goal tracker", {})
            asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
            build_p03_service(ROOT, store).cluster_run(run.id)
            p04 = build_p04_service(ROOT, store)
            p04.judge_run(run.id)
            p04.select_opportunity(run.id, "opp_minimalist_tracker")
            p05 = build_p05_service(ROOT, store)
            p05.generate_scope(run.id)
            p05.confirm_scope(run.id, excluded_feature_ids=[])

            build_p06_service(ROOT, store).generate_scaffold(run.id)

            frontend_app = root / "data" / "runs" / run.id / "output" / "app" / "frontend" / "src" / "App.tsx"
            content = frontend_app.read_text(encoding="utf-8")
            self.assertIn("generated-app-locale", content)
            self.assertIn("Create Goal", content)
            self.assertIn("创建目标", content)
            self.assertIn("<h2>{current.listTitle}</h2>", content)
            self.assertIn("manifest.product_name_localized.zh", content)

    def test_p06_generates_preview_nextjs_supabase_scaffold(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p05(root, template_id="nextjs-supabase")

            detail = build_p06_service(ROOT, store).generate_scaffold(run_id)

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P06"], "completed")
            output_root = root / "data" / "runs" / run_id / "output" / "app"
            manifest = json.loads((output_root / "app-manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["template_id"], "nextjs-supabase")
            self.assertEqual(manifest["scaffold_contract_id"], "nextjs-supabase@0.1.0-preview")
            self.assertIn("NEXT_PUBLIC_SUPABASE_URL", manifest["required_env_vars"])
            self.assertTrue((output_root / "frontend" / "app" / "layout.tsx").exists())
            self.assertTrue((output_root / "frontend" / "components" / "tracker-shell.tsx").exists())
            self.assertTrue((output_root / "supabase" / "config.toml").exists())

            validation = json.loads(
                (root / "data" / "runs" / run_id / "artifacts" / "P06" / "validation-report.json").read_text(encoding="utf-8")
            )
            checks = {item["name"]: item["status"] for item in validation["checks"]}
            self.assertEqual(checks["required-files-present"], "passed")
            self.assertEqual(checks["supabase-config-present"], "passed")
            self.assertEqual(checks["frontend-build"], "pending")
