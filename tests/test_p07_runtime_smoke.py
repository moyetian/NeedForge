from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.p02.service import build_fixture_ingestion_service  # noqa: E402
from app.p03.service import build_p03_service  # noqa: E402
from app.p04.service import build_p04_service  # noqa: E402
from app.p05.service import build_p05_service  # noqa: E402
from app.p06.service import build_p06_service  # noqa: E402
from app.p07.service import P07Service, build_p07_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class RuntimeSmokeServiceTests(unittest.TestCase):
    def _seed_to_p06(self, root: Path, template_id: str | None = None) -> tuple[ControlPlaneStore, str]:
        store = ControlPlaneStore(root)
        constraints = {"template_id": template_id} if template_id else {}
        run = store.create_run("habit tracker", constraints)
        asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=3))
        build_p03_service(ROOT, store).cluster_run(run.id)
        p04 = build_p04_service(ROOT, store)
        p04.judge_run(run.id)
        p04.select_opportunity(run.id, "opp_recovery_first_tracker")
        p05 = build_p05_service(ROOT, store)
        p05.generate_scope(run.id)
        excluded_feature_ids = [] if template_id == "nextjs-supabase" else ["feat_reflection_notes"]
        p05.confirm_scope(run.id, excluded_feature_ids=excluded_feature_ids)
        build_p06_service(ROOT, store).generate_scaffold(run.id)
        return store, run.id

    def _fake_subprocess_run(self, command, cwd, check, capture_output, text, env=None):  # type: ignore[no-untyped-def]
        self.assertTrue(cwd.name == "frontend")
        if command == ["npm", "install"]:
            return subprocess.CompletedProcess(command, 0, stdout="added packages", stderr="")
        if command == ["npm", "run", "build"]:
            return subprocess.CompletedProcess(command, 0, stdout="vite build passed", stderr="")
        raise AssertionError(f"unexpected command: {command}")

    def _fake_backend_smoke(self, run_id: str, backend_root: Path) -> dict[str, object]:
        self.assertEqual(backend_root.name, "backend")
        return {
            "health": {"status": "passed", "response": {"status": "ok"}},
            "manifest": {
                "status": "passed",
                "product_name": "Recovery-First Habit Tracker",
                "selected_opportunity_id": "opp_recovery_first_tracker",
                "included_feature_ids": ["feat_habit_management", "feat_daily_checkin", "feat_recovery_flow"],
            },
            "list_habits": {"status": "passed", "item_count": 1},
            "write_smoke": {
                "status": "passed",
                "created_habit_id": f"habit_{run_id[-4:]}",
                "created_checkin_id": f"chk_{run_id[-4:]}",
                "post_checkin_state": {
                    "checkins": 1,
                    "latest_outcome": "completed",
                    "needs_recovery": False,
                },
            },
        }

    def _fake_nextjs_preview_smoke(self, run_id: str, scaffold_root: Path, frontend_root: Path) -> dict[str, object]:
        self.assertEqual(frontend_root.name, "frontend")
        self.assertEqual(scaffold_root.name, "app")
        return {
            "import": {"status": "passed", "detail": "generated preview manifest loaded successfully"},
            "health": {"status": "passed", "response": {"status": "ok", "path": "/"}},
            "manifest": {
                "status": "passed",
                "template_id": "nextjs-supabase",
                "product_name": "Recovery-First Habit Tracker",
                "selected_opportunity_id": "opp_recovery_first_tracker",
                "included_feature_ids": ["feat_habit_management", "feat_daily_checkin", "feat_recovery_flow"],
            },
            "list_habits": {"status": "passed", "item_count": 1, "detail": "Preview page rendered seeded item `Morning Habit`."},
            "write_smoke": {
                "status": "passed",
                "detail": "Preview page exposed client-side mutation controls.",
                "verified_controls": ["添加项目", "记录一次"],
            },
        }

    def _fake_batch_runtime_smoke(self, run_id: str) -> dict[str, object]:
        return {
            "run_id": run_id,
            "overall_status": "passed",
            "runtime_smoke_report": {
                "run_id": run_id,
                "generated_at": "2026-04-03T00:00:00Z",
                "overall_status": "passed",
                "backend": {
                    "manifest": {"product_name": f"Product for {run_id}"},
                    "write_smoke": {"status": "passed"},
                },
            },
            "validation_report": {"checks": []},
        }

    def _write_regression_set_report(self, root: Path, report_name: str, run_ids: list[str]) -> None:
        research_root = root / "research"
        research_root.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": "2026-04-03T00:00:00Z",
            "samples": [{"run_id": run_id} for run_id in run_ids],
        }
        (research_root / report_name).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @patch("app.p07.runtime_smoke.RuntimeSmokeService._run_backend_smoke")
    @patch("app.p07.runtime_smoke.subprocess.run")
    def test_p07_runtime_smoke_generates_report_and_updates_validation(self, mock_run, mock_backend_smoke) -> None:
        mock_run.side_effect = self._fake_subprocess_run
        mock_backend_smoke.side_effect = self._fake_backend_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)

            result = build_p07_service(ROOT, store).runtime_smoke(run_id)

            self.assertEqual(result["overall_status"], "passed")
            runtime_report = result["runtime_smoke_report"]
            self.assertEqual(runtime_report["schema"], "runtime-smoke-report")
            self.assertEqual(runtime_report["backend"]["health"]["response"]["status"], "ok")
            self.assertEqual(runtime_report["backend"]["write_smoke"]["post_checkin_state"]["checkins"], 1)

            validation_path = root / "data" / "runs" / run_id / "artifacts" / "P06" / "validation-report.json"
            validation_payload = json.loads(validation_path.read_text(encoding="utf-8"))
            checks = {item["name"]: item["status"] for item in validation_payload["checks"]}
            self.assertEqual(checks["manual-runtime-smoke"], "passed")
            self.assertEqual(validation_payload["schema_version"], "1.1.0")

            report_path = root / "data" / "runs" / run_id / "artifacts" / "P07" / "runtime-smoke-report.json"
            self.assertTrue(report_path.exists())

    @patch("app.p07.runtime_smoke.RuntimeSmokeService._run_backend_smoke")
    @patch("app.p07.runtime_smoke.subprocess.run")
    def test_runtime_smoke_api_runs_and_returns_report(self, mock_run, mock_backend_smoke) -> None:
        mock_run.side_effect = self._fake_subprocess_run
        mock_backend_smoke.side_effect = self._fake_backend_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runs/{run_id}/runtime-smoke", route_paths)
                payload = main_module.run_runtime_smoke(run_id)["item"]
                self.assertEqual(payload["overall_status"], "passed")
                self.assertEqual(payload["runtime_smoke_report"]["run_id"], run_id)
            finally:
                main_module.store = original_store

    @patch("app.p07.runtime_smoke.RuntimeSmokeService._run_nextjs_preview_smoke")
    @patch("app.p07.runtime_smoke.subprocess.run")
    def test_runtime_smoke_runs_for_nextjs_preview_template(self, mock_run, mock_preview_smoke) -> None:
        mock_run.side_effect = self._fake_subprocess_run
        mock_preview_smoke.side_effect = self._fake_nextjs_preview_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root, template_id="nextjs-supabase")

            result = build_p07_service(ROOT, store).runtime_smoke(run_id)

            self.assertEqual(result["overall_status"], "passed")
            self.assertEqual(result["runtime_smoke_report"]["backend"]["manifest"]["template_id"], "nextjs-supabase")
            self.assertEqual(result["runtime_smoke_report"]["backend"]["write_smoke"]["status"], "passed")

    @patch("app.p07.runtime_smoke.RuntimeSmokeService._run_nextjs_preview_smoke")
    @patch("app.p07.runtime_smoke.subprocess.run")
    def test_runtime_smoke_api_runs_for_nextjs_preview_template(self, mock_run, mock_preview_smoke) -> None:
        mock_run.side_effect = self._fake_subprocess_run
        mock_preview_smoke.side_effect = self._fake_nextjs_preview_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root, template_id="nextjs-supabase")
            original_store = main_module.store
            try:
                main_module.store = store
                payload = main_module.run_runtime_smoke(run_id)["item"]
                self.assertEqual(payload["overall_status"], "passed")
                self.assertEqual(payload["runtime_smoke_report"]["backend"]["manifest"]["template_id"], "nextjs-supabase")
            finally:
                main_module.store = original_store

    @patch.object(P07Service, "runtime_smoke")
    def test_runtime_smoke_batch_handles_requested_order_and_failures(self, mock_runtime_smoke) -> None:
        mock_runtime_smoke.side_effect = self._fake_batch_runtime_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)
            run_without_scaffold = store.create_run("goal tracker", {})

            result = build_p07_service(ROOT, store).runtime_smoke_batch(
                run_ids=[run_id, "run_missing", run_without_scaffold.id],
                write_research_report=True,
            )

            self.assertEqual(result["overall_status"], "failed")
            self.assertEqual([item["run_id"] for item in result["items"]], [run_id, "run_missing", run_without_scaffold.id])
            self.assertEqual(result["items"][0]["overall_status"], "passed")
            self.assertEqual(result["items"][1]["failure_reason"], "run not found")
            self.assertEqual(result["items"][2]["failure_reason"], "P06 scaffold output is unavailable")
            self.assertEqual(result["summary"]["total_runs"], 3)
            self.assertEqual(result["summary"]["passed_runs"], 1)
            self.assertEqual(result["summary"]["failed_runs"], 2)

            report_paths = result["research_report_paths"]
            self.assertTrue((root / report_paths["json"]).exists())
            self.assertTrue((root / report_paths["md"]).exists())

    @patch.object(P07Service, "runtime_smoke")
    def test_runtime_smoke_batch_api_returns_summary(self, mock_runtime_smoke) -> None:
        mock_runtime_smoke.side_effect = self._fake_batch_runtime_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/runtime-smoke/batch", route_paths)
                payload = main_module.run_runtime_smoke_batch(
                    main_module.RuntimeSmokeBatchRequest(run_ids=[run_id], write_research_report=False)
                )["item"]
                self.assertEqual(payload["overall_status"], "passed")
                self.assertEqual(payload["summary"]["total_runs"], 1)
                self.assertEqual(payload["selection"]["selected_run_ids"], [run_id])
            finally:
                main_module.store = original_store

    @patch.object(P07Service, "runtime_smoke")
    def test_runtime_smoke_batch_supports_named_regression_set(self, mock_runtime_smoke) -> None:
        mock_runtime_smoke.side_effect = self._fake_batch_runtime_smoke
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)
            self._write_regression_set_report(root, "p07-sample-keywords.json", [run_id, "run_missing"])

            result = build_p07_service(ROOT, store).runtime_smoke_batch(
                regression_set="sample-keywords",
                write_research_report=False,
            )

            self.assertEqual(result["selection"]["regression_set"], "sample-keywords")
            self.assertEqual(result["selection"]["regression_set_source"], "research/p07-sample-keywords.json")
            self.assertEqual(result["selection"]["requested_run_ids"], [run_id, "run_missing"])
            self.assertEqual([item["run_id"] for item in result["items"]], [run_id, "run_missing"])
            self.assertEqual(result["items"][1]["failure_reason"], "run not found")
            self.assertTrue(any('Loaded regression set "sample-keywords"' in note for note in result["notes"]))

    def test_list_runtime_smoke_regression_sets_reports_availability(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store, run_id = self._seed_to_p06(root)
            self._write_regression_set_report(root, "p07-sample-keywords.json", [run_id])
            self._write_regression_set_report(root, "p07-runtime-smoke.json", [run_id, "run_other"])

            items = build_p07_service(ROOT, store).list_runtime_smoke_regression_sets()
            by_name = {item["name"]: item for item in items}

            self.assertIn("sample-keywords", by_name)
            self.assertTrue(by_name["sample-keywords"]["exists"])
            self.assertEqual(by_name["sample-keywords"]["run_ids"], [run_id])
            self.assertEqual(by_name["sample-keywords"]["run_count"], 1)
            self.assertIn("runtime-smoke-samples", by_name)
            self.assertEqual(by_name["runtime-smoke-samples"]["run_count"], 2)
