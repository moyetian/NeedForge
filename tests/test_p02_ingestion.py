from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import urllib.parse
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.adapters.base import SourceAdapter  # noqa: E402
from app.p02.adapters.fixture import build_fixture_adapters  # noqa: E402
from app.p02.adapters.live import GooglePlayLiveAdapter, HnAlgoliaLiveAdapter, RedditLiveAdapter  # noqa: E402
from app.p02.contracts import ERROR_CODE_EMPTY_RESULT, ERROR_CODE_SOURCE_UNAVAILABLE, ComplaintRecord, SourceCandidateDebug, SourceCollectResult, SourceCollectionError  # noqa: E402
from app.p02.service import EvidenceIngestionService, build_fixture_ingestion_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


class AlwaysFailAdapter(SourceAdapter):
    source_name = "app-store"

    async def collect(self, query: str, limit: int):  # type: ignore[override]
        raise SourceCollectionError(
            ERROR_CODE_SOURCE_UNAVAILABLE,
            f"{self.source_name} fixture is not configured for {query}",
        )


class DebugSuccessAdapter(SourceAdapter):
    def __init__(self, source_name: str, body: str) -> None:
        self.source_name = source_name
        self.body = body

    async def collect(self, query: str, limit: int):  # type: ignore[override]
        return (await self.collect_with_debug(query=query, limit=limit)).records

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        record = ComplaintRecord(
            id=f"cmp_{self.source_name}_001",
            source=self.source_name,
            source_url=f"https://example.com/{self.source_name}",
            app_or_topic=query,
            rating_or_signal="score:1",
            created_at="2026-03-28T00:00:00Z",
            title=f"{query} issue",
            body=self.body,
            normalized_text=self.body.lower(),
            metadata={"live": True},
        )
        debug_items = [
            SourceCandidateDebug(
                source=self.source_name,
                candidate_id=f"{self.source_name}_accepted",
                title=f"{query} issue",
                body_excerpt=self.body[:80],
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
                candidate_id=f"{self.source_name}_rejected",
                title="weak mention",
                body_excerpt="generic chatter",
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


class DebugEmptyAdapter(SourceAdapter):
    def __init__(self, source_name: str) -> None:
        self.source_name = source_name

    async def collect(self, query: str, limit: int):  # type: ignore[override]
        raise AssertionError("collect should not be called directly")

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        raise SourceCollectionError(
            ERROR_CODE_EMPTY_RESULT,
            f"{self.source_name} returned no complaint records for '{query}'",
            debug_candidates=[
                SourceCandidateDebug(
                    source=self.source_name,
                    candidate_id=f"{self.source_name}_candidate",
                    title=f"{query} mention",
                    body_excerpt="weak mention",
                    source_url=f"https://example.com/{self.source_name}",
                    status="rejected",
                    scores={
                        "topic_score": 2,
                        "complaint_score": 0,
                        "product_signal_score": 1,
                        "promo_penalty": 0,
                        "total_score": 8,
                    },
                    reasons=["weak_complaint_signal"],
                    metadata={},
                )
            ],
        )


class EvidenceIngestionServiceTests(unittest.TestCase):
    def test_fixture_ingestion_writes_p02_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {"audience": "solo builders"})
            service = build_fixture_ingestion_service(ROOT, store)

            detail = asyncio.run(service.ingest_fixture(run.id, limit_per_source=2))

            self.assertEqual(detail["run"]["status"], "running")
            self.assertEqual(detail["run"]["current_phase"], "P02")

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P01"], "completed")
            self.assertEqual(phase_statuses["P02"], "completed")

            p02_artifacts = [artifact for artifact in detail["artifacts"] if artifact["phase_name"] == "P02"]
            self.assertEqual(len(p02_artifacts), 4)

            complaints_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "complaint-records.json"
            report_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "source-collection-report.json"
            self.assertTrue(complaints_path.exists())
            self.assertTrue(report_path.exists())

            complaints_payload = json.loads(complaints_path.read_text(encoding="utf-8"))
            report_payload = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(complaints_payload["schema"], "complaint-records")
            self.assertEqual(len(complaints_payload["items"]), 6)
            self.assertEqual(report_payload["successful_sources"], ["google-play", "reddit", "hn-algolia"])
            self.assertFalse(report_payload["degraded"])

    def test_fixture_ingestion_resolves_keyword_specific_fixture_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {"audience": "solo builders"})
            service = build_fixture_ingestion_service(ROOT, store)

            detail = asyncio.run(service.ingest_fixture(run.id, limit_per_source=2))

            self.assertEqual(detail["run"]["current_phase"], "P02")

            complaints_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "complaint-records.json"
            complaints_payload = json.loads(complaints_path.read_text(encoding="utf-8"))
            self.assertEqual(complaints_payload["query"], "routine tracker")
            self.assertEqual(len(complaints_payload["items"]), 6)

    def test_fixture_ingestion_supports_degraded_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            adapters = build_fixture_adapters(ROOT)
            adapters["app-store"] = AlwaysFailAdapter()
            service = EvidenceIngestionService(store=store, adapters=adapters)

            detail = asyncio.run(
                service.ingest_fixture(
                    run.id,
                    sources=["google-play", "reddit", "app-store"],
                    limit_per_source=1,
                )
            )

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P02"], "completed")

            report_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "source-collection-report.json"
            report_payload = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(report_payload["degraded"])
            self.assertEqual(report_payload["successful_sources"], ["google-play", "reddit"])
            self.assertEqual(report_payload["failed_sources"], ["app-store"])

    def test_fixture_ingestion_fails_below_minimum_source_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            adapters = build_fixture_adapters(ROOT)
            adapters["app-store"] = AlwaysFailAdapter()
            service = EvidenceIngestionService(store=store, adapters=adapters)

            with self.assertRaises(RuntimeError):
                asyncio.run(
                    service.ingest_fixture(
                        run.id,
                        sources=["google-play", "app-store"],
                        limit_per_source=1,
                    )
                )

            detail = store.get_run_detail(run.id).to_dict()
            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(detail["run"]["status"], "failed")
            self.assertEqual(phase_statuses["P02"], "failed")

    def test_live_ingestion_writes_source_candidates_debug_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("habit tracker", {})
            adapters = {
                "reddit": DebugSuccessAdapter("reddit", "I tried several habit tracker apps and they keep failing."),
                "hn-algolia": DebugSuccessAdapter("hn-algolia", "The reminder setup is frustrating and easy to miss."),
            }
            service = EvidenceIngestionService(store=store, adapters=adapters)

            detail = asyncio.run(service.ingest_live(run.id, sources=["reddit", "hn-algolia"], limit_per_source=1))

            phase_statuses = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
            self.assertEqual(phase_statuses["P02"], "completed")

            debug_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "source-candidates-debug.json"
            self.assertTrue(debug_path.exists())

            debug_payload = json.loads(debug_path.read_text(encoding="utf-8"))
            self.assertEqual(debug_payload["schema"], "source-candidates-debug")
            self.assertEqual(len(debug_payload["items"]), 4)
            self.assertEqual(sum(1 for item in debug_payload["items"] if item["status"] == "accepted"), 2)

    def test_live_ingestion_failure_still_writes_report_and_debug_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            store = ControlPlaneStore(root / "test.db")
            run = store.create_run("routine tracker", {})
            adapters = {
                "reddit": DebugEmptyAdapter("reddit"),
                "hn-algolia": DebugEmptyAdapter("hn-algolia"),
            }
            service = EvidenceIngestionService(store=store, adapters=adapters)

            with self.assertRaises(RuntimeError):
                asyncio.run(service.ingest_live(run.id, sources=["reddit", "hn-algolia"], limit_per_source=1))

            report_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "source-collection-report.json"
            debug_path = root / "data" / "runs" / run.id / "artifacts" / "P02" / "source-candidates-debug.json"
            self.assertTrue(report_path.exists())
            self.assertTrue(debug_path.exists())

            report_payload = json.loads(report_path.read_text(encoding="utf-8"))
            debug_payload = json.loads(debug_path.read_text(encoding="utf-8"))
            self.assertEqual(report_payload["failed_sources"], ["reddit", "hn-algolia"])
            self.assertEqual(len(debug_payload["items"]), 2)


class LiveAdapterTests(unittest.TestCase):
    def test_reddit_live_adapter_normalizes_public_json(self) -> None:
        def fake_fetch_json(_: str):
            return {
                "data": {
                    "children": [
                        {
                            "data": {
                                "id": "abc123",
                                "title": "Habit tracker apps punish missed days",
                                "selftext": "I need softer reminders and a better recovery flow.",
                                "permalink": "/r/productivity/comments/abc123/example",
                                "score": 42,
                                "created_utc": 1710000000,
                                "subreddit": "productivity",
                            }
                        }
                    ]
                }
            }

        records = asyncio.run(RedditLiveAdapter(fetch_json=fake_fetch_json).collect("habit tracker", 1))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source, "reddit")
        self.assertIn("recovery flow", records[0].body)

    def test_hn_algolia_live_adapter_normalizes_comment_html(self) -> None:
        def fake_fetch_json(_: str):
            return {
                "hits": [
                    {
                        "objectID": "999",
                        "story_title": "Habit tracker tradeoffs",
                        "comment_text": "<p>The real gap is recovery after missing days.</p>",
                        "story_url": "https://example.com/story",
                        "points": 17,
                        "created_at": "2026-03-01T00:00:00Z",
                        "author": "maker",
                    }
                ]
            }

        records = asyncio.run(HnAlgoliaLiveAdapter(fetch_json=fake_fetch_json).collect("habit tracker", 1))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source, "hn-algolia")
        self.assertEqual(records[0].body, "The real gap is recovery after missing days.")

    def test_hn_algolia_live_adapter_rejects_weak_contextual_mentions(self) -> None:
        def fake_fetch_json(_: str):
            return {
                "hits": [
                    {
                        "objectID": "1001",
                        "story_title": "Ask HN: How to make it as a junior?",
                        "comment_text": "<p>I use a habit tracker sometimes, but the bigger issue is staying focused while job hunting.</p>",
                        "story_url": "https://example.com/story",
                        "points": 12,
                        "created_at": "2026-03-01T00:00:00Z",
                        "author": "maker",
                    }
                ]
            }

        with self.assertRaises(SourceCollectionError) as context:
            asyncio.run(HnAlgoliaLiveAdapter(fetch_json=fake_fetch_json).collect("habit tracker", 1))

        self.assertEqual(context.exception.code, ERROR_CODE_EMPTY_RESULT)

    def test_google_play_live_adapter_surfaces_signin_requirement(self) -> None:
        def fake_fetch_text(url: str) -> str:
            if "store/search" in url:
                return '<a href="/store/apps/details?id=com.example.app&hl=en_US">'
            return "<html><body>https://accounts.google.com/v3/signin/identifier</body></html>"

        adapter = GooglePlayLiveAdapter(fetch_text=fake_fetch_text)

        with self.assertRaises(SourceCollectionError) as context:
            asyncio.run(adapter.collect("habit tracker", 1))

        self.assertEqual(context.exception.code, ERROR_CODE_SOURCE_UNAVAILABLE)

    def test_reddit_live_adapter_uses_routine_tracker_query_variants(self) -> None:
        seen_queries: list[str] = []

        def fake_fetch_json(url: str):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("q", [""])[0]
            seen_queries.append(query)
            if query == "daily routine app":
                return {
                    "data": {
                        "children": [
                            {
                                "data": {
                                    "id": "routine123",
                                    "title": "Daily routine app keeps skipping reminders",
                                    "selftext": "I tried several daily routine apps and the reminder setup keeps failing me.",
                                    "permalink": "/r/productivity/comments/routine123/example",
                                    "score": 25,
                                    "created_utc": 1710000000,
                                    "subreddit": "productivity",
                                }
                            }
                        ]
                    }
                }
            return {"data": {"children": []}}

        records = asyncio.run(RedditLiveAdapter(fetch_json=fake_fetch_json).collect("routine tracker", 1))

        self.assertEqual(len(records), 1)
        self.assertIn("daily routine app", seen_queries)
        self.assertEqual(records[0].source, "reddit")

    def test_hn_algolia_live_adapter_uses_routine_tracker_query_variants(self) -> None:
        seen_queries: list[str] = []

        def fake_fetch_json(url: str):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("query", [""])[0]
            seen_queries.append(query)
            if query == "daily routine app":
                return {
                    "hits": [
                        {
                            "objectID": "routine-hn-1",
                            "story_title": "Daily routine app tradeoffs",
                            "comment_text": "<p>Every daily routine app I tried feels broken once reminders and quick logging get complicated.</p>",
                            "story_url": "https://example.com/daily-routine-app",
                            "points": 14,
                            "created_at": "2026-03-01T00:00:00Z",
                            "author": "maker",
                        }
                    ]
                }
            return {"hits": []}

        records = asyncio.run(HnAlgoliaLiveAdapter(fetch_json=fake_fetch_json).collect("routine tracker", 1))

        self.assertEqual(len(records), 1)
        self.assertIn("daily routine app", seen_queries)
        self.assertEqual(records[0].source, "hn-algolia")
