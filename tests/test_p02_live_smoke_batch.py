from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import app.main as main_module  # noqa: E402
from app.p02.adapters.base import SourceAdapter  # noqa: E402
from app.p02.contracts import ERROR_CODE_SOURCE_UNAVAILABLE, ComplaintRecord, SourceCandidateDebug, SourceCollectResult, SourceCollectionError  # noqa: E402
from app.p02.service import EvidenceIngestionService, build_live_smoke_batch_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class BatchSuccessAdapter(SourceAdapter):
    def __init__(self, source_name: str) -> None:
        self.source_name = source_name

    async def collect(self, query: str, limit: int):  # type: ignore[override]
        return (await self.collect_with_debug(query=query, limit=limit)).records

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        record = ComplaintRecord(
            id=f"cmp_{self.source_name}_{query.replace(' ', '_')}",
            source=self.source_name,
            source_url=f"https://example.com/{self.source_name}",
            app_or_topic=query,
            rating_or_signal="score:1",
            created_at="2026-04-03T00:00:00Z",
            title=f"{query} issue",
            body=f"{query} users keep complaining about {self.source_name}",
            normalized_text=f"{query} users keep complaining about {self.source_name}",
            metadata={"live": True},
        )
        debug_items = [
            SourceCandidateDebug(
                source=self.source_name,
                candidate_id=f"{self.source_name}_{query}_accepted".replace(" ", "_"),
                title=f"{query} accepted",
                body_excerpt="accepted",
                source_url=f"https://example.com/{self.source_name}/accepted",
                status="accepted",
                scores={
                    "topic_score": 5,
                    "complaint_score": 3,
                    "product_signal_score": 2,
                    "promo_penalty": 0,
                    "total_score": 30,
                },
                reasons=[],
                metadata={},
            ),
            SourceCandidateDebug(
                source=self.source_name,
                candidate_id=f"{self.source_name}_{query}_rejected".replace(" ", "_"),
                title=f"{query} rejected",
                body_excerpt="rejected",
                source_url=f"https://example.com/{self.source_name}/rejected",
                status="rejected",
                scores={
                    "topic_score": 1,
                    "complaint_score": 0,
                    "product_signal_score": 1,
                    "promo_penalty": 0,
                    "total_score": 6,
                },
                reasons=["weak_complaint_signal"],
                metadata={},
            ),
        ]
        return SourceCollectResult(records=[record][:limit], debug_candidates=debug_items)


class BatchAlwaysFailAdapter(SourceAdapter):
    def __init__(self, source_name: str) -> None:
        self.source_name = source_name

    async def collect(self, query: str, limit: int):  # type: ignore[override]
        raise SourceCollectionError(
            ERROR_CODE_SOURCE_UNAVAILABLE,
            f"{self.source_name} is unavailable for {query}",
        )


class FakeP02LiveSmokeBatchService:
    def list_plans(self) -> list[dict[str, object]]:
        return [
            {
                "name": "community-only-live",
                "description": "fake plan",
                "item_count": 3,
                "keywords": ["habit tracker", "routine tracker", "goal tracker"],
                "sources": ["hn-algolia", "reddit"],
            }
        ]

    def run_plan(self, plan_name: str, output_prefix: str | None = None) -> dict[str, object]:
        if plan_name == "unsupported":
            raise ValueError("unsupported live smoke plan: unsupported")
        return {
            "plan_name": plan_name,
            "overall_status": "passed",
            "summary": {
                "total_runs": 3,
                "passed_runs": 3,
                "failed_runs": 0,
                "degraded_runs": 0,
                "total_records": 6,
            },
            "report_paths": {
                "json": output_prefix or "research/p02-live-smoke-community-only-live.json",
                "md": "research/p02-live-smoke-community-only-live.md",
            },
        }


class LiveSmokeBatchServiceTests(unittest.TestCase):
    def test_list_live_smoke_plans_returns_builtins(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            service = build_live_smoke_batch_service(ROOT, store, live_service=EvidenceIngestionService(store, adapters={}))

            items = service.list_plans()
            by_name = {item["name"]: item for item in items}

            self.assertIn("sample-keywords-live", by_name)
            self.assertIn("community-only-live", by_name)
            self.assertIn("stable-community-baseline", by_name)
            self.assertIn("nextjs-supabase-preview", by_name)
            self.assertEqual(by_name["sample-keywords-live"]["item_count"], 3)
            self.assertEqual(by_name["community-only-live"]["sources"], ["hn-algolia", "reddit"])
            self.assertEqual(by_name["stable-community-baseline"]["keywords"], ["habit tracker", "goal tracker"])
            self.assertEqual(by_name["nextjs-supabase-preview"]["keywords"], ["habit tracker", "goal tracker"])

    def test_run_plan_writes_passed_report_for_community_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            live_service = EvidenceIngestionService(
                store=store,
                adapters={
                    "reddit": BatchSuccessAdapter("reddit"),
                    "hn-algolia": BatchSuccessAdapter("hn-algolia"),
                },
            )
            service = build_live_smoke_batch_service(ROOT, store, live_service=live_service)

            result = service.run_plan("community-only-live")

            self.assertEqual(result["overall_status"], "passed")
            self.assertEqual(result["summary"]["total_runs"], 3)
            self.assertEqual(result["summary"]["passed_runs"], 3)
            self.assertEqual(result["summary"]["failed_runs"], 0)
            self.assertEqual(result["summary"]["degraded_runs"], 0)
            self.assertTrue(all(item["overall_status"] == "passed" for item in result["items"]))
            self.assertTrue((root / result["report_paths"]["json"]).exists())
            self.assertTrue((root / result["report_paths"]["md"]).exists())

    def test_run_plan_reports_degraded_success_when_google_play_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            live_service = EvidenceIngestionService(
                store=store,
                adapters={
                    "google-play": BatchAlwaysFailAdapter("google-play"),
                    "reddit": BatchSuccessAdapter("reddit"),
                    "hn-algolia": BatchSuccessAdapter("hn-algolia"),
                },
            )
            service = build_live_smoke_batch_service(ROOT, store, live_service=live_service)

            result = service.run_plan("sample-keywords-live")

            self.assertEqual(result["overall_status"], "passed")
            self.assertEqual(result["summary"]["degraded_runs"], 3)
            self.assertTrue(all(item["degraded"] for item in result["items"]))
            self.assertTrue(all("google-play" in item["failed_sources"] for item in result["items"]))

            report_payload = json.loads((root / result["report_paths"]["json"]).read_text(encoding="utf-8"))
            self.assertEqual(report_payload["plan_name"], "sample-keywords-live")
            self.assertEqual(report_payload["summary"]["degraded_runs"], 3)

    def test_run_plan_reports_failure_below_minimum_source_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            live_service = EvidenceIngestionService(
                store=store,
                adapters={
                    "reddit": BatchSuccessAdapter("reddit"),
                    "hn-algolia": BatchAlwaysFailAdapter("hn-algolia"),
                },
            )
            service = build_live_smoke_batch_service(ROOT, store, live_service=live_service)

            result = service.run_plan("community-only-live")

            self.assertEqual(result["overall_status"], "failed")
            self.assertEqual(result["summary"]["failed_runs"], 3)
            self.assertTrue(all(item["overall_status"] == "failed" for item in result["items"]))
            self.assertTrue(all(item["error_code"] == "minimum_sources_not_met" for item in result["items"]))

    @patch("app.main.build_live_smoke_batch_service")
    def test_live_smoke_plan_discovery_api_lists_builtins(self, mock_build_service) -> None:
        mock_build_service.return_value = FakeP02LiveSmokeBatchService()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/p02/live-smoke/plans", route_paths)
                payload = main_module.list_p02_live_smoke_plans()["items"]
                self.assertEqual(payload[0]["name"], "community-only-live")
                self.assertEqual(payload[0]["item_count"], 3)
            finally:
                main_module.store = original_store

    @patch("app.main.build_live_smoke_batch_service")
    def test_live_smoke_batch_api_returns_summary(self, mock_build_service) -> None:
        mock_build_service.return_value = FakeP02LiveSmokeBatchService()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                route_paths = {route.path for route in main_module.app.routes}
                self.assertIn("/api/p02/live-smoke/batch", route_paths)
                payload = main_module.run_p02_live_smoke_batch(
                    main_module.P02LiveSmokeBatchRequest(
                        plan_name="community-only-live",
                        output_prefix="research/custom-p02-live",
                    )
                )["item"]
                self.assertEqual(payload["plan_name"], "community-only-live")
                self.assertEqual(payload["overall_status"], "passed")
                self.assertEqual(payload["summary"]["total_runs"], 3)
                self.assertEqual(payload["report_paths"]["json"], "research/custom-p02-live")
            finally:
                main_module.store = original_store

    @patch("app.main.build_live_smoke_batch_service")
    def test_live_smoke_batch_api_surfaces_bad_plan_as_http_400(self, mock_build_service) -> None:
        mock_build_service.return_value = FakeP02LiveSmokeBatchService()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            original_store = main_module.store
            try:
                main_module.store = store
                with self.assertRaises(main_module.HTTPException) as ctx:
                    main_module.run_p02_live_smoke_batch(
                        main_module.P02LiveSmokeBatchRequest(plan_name="unsupported")
                    )
                self.assertEqual(ctx.exception.status_code, 400)
                self.assertIn("unsupported live smoke plan", str(ctx.exception.detail))
            finally:
                main_module.store = original_store


if __name__ == "__main__":
    unittest.main()
