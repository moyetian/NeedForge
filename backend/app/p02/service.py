from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from ..store import ControlPlaneStore, utc_now
from .adapters.base import SourceAdapter
from .adapters.fixture import build_fixture_adapters
from .adapters.live import build_live_adapters
from .contracts import (
    COMPLAINT_RECORD_SCHEMA_NAME,
    COMPLAINT_RECORD_SCHEMA_VERSION,
    COMPLAINT_RECORDS_SCHEMA_NAME,
    COMPLAINT_RECORDS_SCHEMA_VERSION,
    DEFAULT_SOURCES,
    ERROR_CODE_MINIMUM_SOURCES_NOT_MET,
    MIN_SUCCESS_SOURCES,
    SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
    SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
    SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
    SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
    ComplaintRecord,
    SourceCandidateDebug,
    SourceCollectResult,
    SourceCollectionEntry,
    SourceCollectionError,
)


class EvidenceIngestionService:
    def __init__(
        self,
        store: ControlPlaneStore,
        adapters: dict[str, SourceAdapter],
        min_success_sources: int = MIN_SUCCESS_SOURCES,
    ) -> None:
        self.store = store
        self.adapters = adapters
        self.min_success_sources = min_success_sources

    async def ingest_fixture(
        self,
        run_id: str,
        sources: list[str] | None = None,
        limit_per_source: int = 3,
    ) -> dict[str, Any]:
        return await self._ingest(
            run_id=run_id,
            sources=sources,
            limit_per_source=limit_per_source,
            mode="fixture",
        )

    async def ingest_live(
        self,
        run_id: str,
        sources: list[str] | None = None,
        limit_per_source: int = 3,
    ) -> dict[str, Any]:
        return await self._ingest(
            run_id=run_id,
            sources=sources,
            limit_per_source=limit_per_source,
            mode="live",
        )

    async def _ingest(
        self,
        run_id: str,
        sources: list[str] | None,
        limit_per_source: int,
        mode: str,
    ) -> dict[str, Any]:
        if limit_per_source < 1:
            raise ValueError("limit_per_source must be >= 1")
        if mode not in {"fixture", "live"}:
            raise ValueError(f"unsupported ingestion mode: {mode}")

        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        selected_sources = sources or list(DEFAULT_SOURCES)
        self._validate_sources(selected_sources)
        self._bootstrap_p01_if_needed(run_id)

        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P02",
            message=f"P02 {mode} ingestion started.",
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P02",
            status="running",
            detail={
                "mode": mode,
                "query": run.keyword,
                "sources": selected_sources,
                "limit_per_source": limit_per_source,
            },
        )

        complaint_records: list[ComplaintRecord] = []
        report_entries: list[SourceCollectionEntry] = []
        debug_candidates: list[SourceCandidateDebug] = []

        for source_name in selected_sources:
            adapter = self.adapters[source_name]
            try:
                result = await adapter.collect_with_debug(query=run.keyword, limit=limit_per_source)
            except SourceCollectionError as error:
                debug_candidates.extend(error.debug_candidates)
                entry = SourceCollectionEntry(
                    source=source_name,
                    status="failed",
                    record_count=0,
                    error_code=error.code,
                    error_message=error.message,
                    retryable=error.retryable,
                )
                report_entries.append(entry)
                self.store.append_event(
                    run_id=run_id,
                    level="error",
                    event_type="source-collection",
                    message=f"{source_name} failed during P02 {mode} collection.",
                    detail=entry.to_dict() | {"mode": mode},
                )
                continue

            debug_candidates.extend(result.debug_candidates)
            records = result.records
            complaint_records.extend(records)
            entry = SourceCollectionEntry(
                source=source_name,
                status="succeeded",
                record_count=len(records),
            )
            report_entries.append(entry)
            self.store.append_event(
                run_id=run_id,
                level="info",
                event_type="source-collection",
                message=f"{source_name} collected {len(records)} complaint records in {mode} mode.",
                detail=entry.to_dict() | {"mode": mode},
            )

        successful_sources = [entry.source for entry in report_entries if entry.status == "succeeded"]
        failed_sources = [entry.source for entry in report_entries if entry.status == "failed"]
        collection_report_payload = self._build_report_payload(
            run_id=run_id,
            query=run.keyword,
            report_entries=report_entries,
            complaint_records=complaint_records,
        )
        debug_payload = self._build_debug_payload(
            run_id=run_id,
            query=run.keyword,
            mode=mode,
            debug_candidates=debug_candidates,
        )

        if len(successful_sources) < self.min_success_sources or not complaint_records:
            self.store.save_artifact(
                run_id=run_id,
                phase_name="P02",
                artifact_name="source-collection-report",
                format_name="json",
                content=collection_report_payload,
                schema_name=SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
                schema_version=SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
            )
            self.store.save_artifact(
                run_id=run_id,
                phase_name="P02",
                artifact_name="source-collection-report",
                format_name="md",
                content=self._render_report_markdown(collection_report_payload),
                schema_name=SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
                schema_version=SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
            )
            if debug_candidates:
                self.store.save_artifact(
                    run_id=run_id,
                    phase_name="P02",
                    artifact_name="source-candidates-debug",
                    format_name="json",
                    content=debug_payload,
                    schema_name=SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
                    schema_version=SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
                )
                self.store.save_artifact(
                    run_id=run_id,
                    phase_name="P02",
                    artifact_name="source-candidates-debug",
                    format_name="md",
                    content=self._render_debug_markdown(debug_payload),
                    schema_name=SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
                    schema_version=SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
                )
            failure_detail = {
                "mode": mode,
                "query": run.keyword,
                "successful_sources": successful_sources,
                "failed_sources": failed_sources,
                "minimum_required": self.min_success_sources,
                "record_count": len(complaint_records),
                "artifacts": (
                    ["source-collection-report", "source-candidates-debug"]
                    if debug_candidates
                    else ["source-collection-report"]
                ),
            }
            self.store.set_phase_status(
                run_id,
                phase_name="P02",
                status="failed",
                detail=failure_detail,
            )
            self.store.transition_run(
                run_id,
                status="failed",
                current_phase="P02",
                message=f"P02 {mode} ingestion failed to meet minimum source threshold.",
                error_code=ERROR_CODE_MINIMUM_SOURCES_NOT_MET,
                error_message="fewer than 2 sources returned complaint records",
            )
            raise RuntimeError(f"P02 {mode} ingestion failed to meet minimum source threshold")

        complaint_payload = self._build_complaint_payload(
            run_id=run_id,
            query=run.keyword,
            report_entries=report_entries,
            complaint_records=complaint_records,
        )

        self.store.save_artifact(
            run_id=run_id,
            phase_name="P02",
            artifact_name="complaint-records",
            format_name="json",
            content=complaint_payload,
            schema_name=COMPLAINT_RECORDS_SCHEMA_NAME,
            schema_version=COMPLAINT_RECORDS_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P02",
            artifact_name="complaint-records",
            format_name="md",
            content=self._render_complaints_markdown(complaint_payload),
            schema_name=COMPLAINT_RECORDS_SCHEMA_NAME,
            schema_version=COMPLAINT_RECORDS_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P02",
            artifact_name="source-collection-report",
            format_name="json",
            content=collection_report_payload,
            schema_name=SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
            schema_version=SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P02",
            artifact_name="source-collection-report",
            format_name="md",
            content=self._render_report_markdown(collection_report_payload),
            schema_name=SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
            schema_version=SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
        )
        if debug_candidates:
            self.store.save_artifact(
                run_id=run_id,
                phase_name="P02",
                artifact_name="source-candidates-debug",
                format_name="json",
                content=debug_payload,
                schema_name=SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
                schema_version=SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
            )
            self.store.save_artifact(
                run_id=run_id,
                phase_name="P02",
                artifact_name="source-candidates-debug",
                format_name="md",
                content=self._render_debug_markdown(debug_payload),
                schema_name=SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
                schema_version=SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
            )

        self.store.set_phase_status(
            run_id,
            phase_name="P02",
            status="completed",
            detail={
                "mode": mode,
                "query": run.keyword,
                "successful_sources": successful_sources,
                "failed_sources": failed_sources,
                "record_count": len(complaint_records),
                "degraded": bool(failed_sources),
                "artifacts": (
                    ["complaint-records", "source-collection-report", "source-candidates-debug"]
                    if debug_candidates
                    else ["complaint-records", "source-collection-report"]
                ),
            },
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P02",
            message=f"P02 {mode} ingestion completed.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def _validate_sources(self, sources: list[str]) -> None:
        unknown_sources = [source for source in sources if source not in self.adapters]
        if unknown_sources:
            raise ValueError(f"unsupported sources: {', '.join(unknown_sources)}")

    def _bootstrap_p01_if_needed(self, run_id: str) -> None:
        detail = self.store.get_run_detail(run_id)
        p01 = next(phase for phase in detail.phases if phase.phase_name == "P01")
        if p01.status == "pending":
            self.store.set_phase_status(
                run_id,
                phase_name="P01",
                status="completed",
                detail={
                    "mode": "bootstrap",
                    "reason": "control-plane foundation is already provisioned for all runs",
                },
            )

    def _build_complaint_payload(
        self,
        run_id: str,
        query: str,
        report_entries: list[SourceCollectionEntry],
        complaint_records: list[ComplaintRecord],
    ) -> dict[str, Any]:
        return {
            "schema": COMPLAINT_RECORDS_SCHEMA_NAME,
            "schema_version": COMPLAINT_RECORDS_SCHEMA_VERSION,
            "record_schema": {
                "name": COMPLAINT_RECORD_SCHEMA_NAME,
                "version": COMPLAINT_RECORD_SCHEMA_VERSION,
            },
            "run_id": run_id,
            "query": query,
            "generated_at": utc_now(),
            "degraded": any(entry.status == "failed" for entry in report_entries),
            "sources_requested": [entry.source for entry in report_entries],
            "successful_sources": [entry.source for entry in report_entries if entry.status == "succeeded"],
            "failed_sources": [entry.source for entry in report_entries if entry.status == "failed"],
            "items": [record.to_dict() for record in complaint_records],
        }

    def _build_report_payload(
        self,
        run_id: str,
        query: str,
        report_entries: list[SourceCollectionEntry],
        complaint_records: list[ComplaintRecord],
    ) -> dict[str, Any]:
        return {
            "schema": SOURCE_COLLECTION_REPORT_SCHEMA_NAME,
            "schema_version": SOURCE_COLLECTION_REPORT_SCHEMA_VERSION,
            "run_id": run_id,
            "query": query,
            "generated_at": utc_now(),
            "minimum_success_sources": self.min_success_sources,
            "degraded": any(entry.status == "failed" for entry in report_entries),
            "total_records": len(complaint_records),
            "sources": [entry.to_dict() for entry in report_entries],
            "successful_sources": [entry.source for entry in report_entries if entry.status == "succeeded"],
            "failed_sources": [entry.source for entry in report_entries if entry.status == "failed"],
        }

    def _build_debug_payload(
        self,
        run_id: str,
        query: str,
        mode: str,
        debug_candidates: list[SourceCandidateDebug],
    ) -> dict[str, Any]:
        return {
            "schema": SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME,
            "schema_version": SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION,
            "run_id": run_id,
            "query": query,
            "mode": mode,
            "generated_at": utc_now(),
            "items": [candidate.to_dict() for candidate in debug_candidates],
        }

    def _render_complaints_markdown(self, payload: dict[str, Any]) -> str:
        source_lines = "\n".join(f"- `{source}`" for source in payload["successful_sources"])
        failed_lines = "\n".join(f"- `{source}`" for source in payload["failed_sources"]) or "- none"
        sample_lines = "\n".join(
            f"- `{item['source']}`: {item['title']} - {item['body']}"
            for item in payload["items"][:5]
        )
        return f"""# Complaint Records

- Run ID: `{payload["run_id"]}`
- Query: `{payload["query"]}`
- Generated At: `{payload["generated_at"]}`
- Total Records: `{len(payload["items"])}`
- Degraded: `{payload["degraded"]}`

## Successful Sources

{source_lines}

## Failed Sources

{failed_lines}

## Sample Records

{sample_lines}
"""

    def _render_report_markdown(self, payload: dict[str, Any]) -> str:
        source_lines = "\n".join(
            f"- `{item['source']}`: `{item['status']}` - {item['record_count']} records"
            + (
                f" - {item['error_code']}: {item['error_message']}"
                if item["error_code"]
                else ""
            )
            for item in payload["sources"]
        )
        return f"""# Source Collection Report

- Run ID: `{payload["run_id"]}`
- Query: `{payload["query"]}`
- Generated At: `{payload["generated_at"]}`
- Minimum Success Sources: `{payload["minimum_success_sources"]}`
- Degraded: `{payload["degraded"]}`
- Total Records: `{payload["total_records"]}`

## Source Statuses

{source_lines}
"""

    def _render_debug_markdown(self, payload: dict[str, Any]) -> str:
        accepted_count = sum(1 for item in payload["items"] if item["status"] == "accepted")
        rejected_count = sum(1 for item in payload["items"] if item["status"] == "rejected")
        lines = "\n".join(
            f"- `{item['source']}` `{item['status']}` score={item['scores']['total_score']} `{item['candidate_id']}`"
            + (f" reasons={', '.join(item['reasons'])}" if item["reasons"] else "")
            + f" :: {item['title']}"
            for item in payload["items"][:20]
        )
        return f"""# Source Candidates Debug

- Run ID: `{payload["run_id"]}`
- Query: `{payload["query"]}`
- Mode: `{payload["mode"]}`
- Generated At: `{payload["generated_at"]}`
- Accepted Candidates: `{accepted_count}`
- Rejected Candidates: `{rejected_count}`

## Candidate Decisions

{lines}
"""


P02_LIVE_SMOKE_BATCH_REPORT_SCHEMA_NAME = "p02-live-smoke-batch-report"
P02_LIVE_SMOKE_BATCH_REPORT_SCHEMA_VERSION = "1.0.0"
P02_LIVE_SMOKE_PLANS: dict[str, dict[str, Any]] = {
    "sample-keywords-live": {
        "description": "Run live P02 ingestion for the three representative tracker keywords against reddit, hn-algolia, and google-play.",
        "items": [
            {
                "keyword": "habit tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["google-play", "reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "routine tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["google-play", "reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "goal tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["google-play", "reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
        ],
    },
    "community-only-live": {
        "description": "Run live P02 ingestion for the representative tracker keywords against the more stable community sources only.",
        "items": [
            {
                "keyword": "habit tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "routine tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "goal tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
        ],
    },
    "stable-community-baseline": {
        "description": "Run live P02 ingestion only for the currently stable community-backed tracker keywords.",
        "items": [
            {
                "keyword": "habit tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "goal tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
        ],
    },
    "nextjs-supabase-preview": {
        "description": "Run live P02 ingestion for the preview Next.js + Supabase template gate keywords.",
        "items": [
            {
                "keyword": "habit tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
            {
                "keyword": "goal tracker",
                "audience": "solo builders",
                "exclusions": ["native-mobile"],
                "sources": ["reddit", "hn-algolia"],
                "limit_per_source": 1,
            },
        ],
    },
}


class LiveSmokeBatchService:
    def __init__(
        self,
        project_root: Path,
        store: ControlPlaneStore,
        live_service: EvidenceIngestionService | None = None,
    ) -> None:
        self.project_root = project_root
        self.store = store
        self.live_service = live_service or build_live_ingestion_service(store)

    def list_plans(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name, plan in P02_LIVE_SMOKE_PLANS.items():
            plan_items = list(plan["items"])
            items.append(
                {
                    "name": name,
                    "description": str(plan["description"]),
                    "item_count": len(plan_items),
                    "keywords": [str(item["keyword"]) for item in plan_items],
                    "sources": sorted({source for item in plan_items for source in item["sources"]}),
                }
            )
        return items

    def run_plan(self, plan_name: str, output_prefix: str | None = None) -> dict[str, Any]:
        if plan_name not in P02_LIVE_SMOKE_PLANS:
            supported = ", ".join(sorted(P02_LIVE_SMOKE_PLANS))
            raise ValueError(f"unsupported live smoke plan: {plan_name}; supported values: {supported}")

        plan = P02_LIVE_SMOKE_PLANS[plan_name]
        plan_items = list(plan["items"])
        report_items: list[dict[str, Any]] = []

        for index, item in enumerate(plan_items):
            keyword = str(item["keyword"])
            audience = str(item.get("audience", ""))
            exclusions = [str(value) for value in item.get("exclusions", [])]
            sources = [str(value) for value in item["sources"]]
            limit_per_source = int(item["limit_per_source"])
            run = self.store.create_run(
                keyword=keyword,
                constraints={
                    "audience": audience,
                    "exclusions": exclusions,
                    "live_smoke_plan": {
                        "name": plan_name,
                        "index": index,
                        "sources": sources,
                        "limit_per_source": limit_per_source,
                    },
                },
            )

            try:
                asyncio.run(
                    self.live_service.ingest_live(
                        run.id,
                        sources=sources,
                        limit_per_source=limit_per_source,
                    )
                )
                report_items.append(
                    self._build_success_item(
                        run_id=run.id,
                        keyword=keyword,
                        audience=audience,
                        exclusions=exclusions,
                        sources=sources,
                        limit_per_source=limit_per_source,
                    )
                )
            except Exception as exc:
                report_items.append(
                    self._build_failure_item(
                        run_id=run.id,
                        keyword=keyword,
                        audience=audience,
                        exclusions=exclusions,
                        sources=sources,
                        limit_per_source=limit_per_source,
                        failure_reason=str(exc),
                    )
                )

        passed_runs = sum(1 for item in report_items if item["overall_status"] == "passed")
        failed_runs = len(report_items) - passed_runs
        degraded_runs = sum(1 for item in report_items if item["degraded"])
        total_records = sum(int(item["record_count"]) for item in report_items)
        overall_status = "passed" if failed_runs == 0 else "failed"
        normalized_output_prefix = output_prefix or f"research/p02-live-smoke-{plan_name}"

        report = {
            "schema": P02_LIVE_SMOKE_BATCH_REPORT_SCHEMA_NAME,
            "schema_version": P02_LIVE_SMOKE_BATCH_REPORT_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "plan_name": plan_name,
            "plan_description": str(plan["description"]),
            "overall_status": overall_status,
            "summary": {
                "total_runs": len(report_items),
                "passed_runs": passed_runs,
                "failed_runs": failed_runs,
                "degraded_runs": degraded_runs,
                "total_records": total_records,
            },
            "items": report_items,
            "notes": [
                f'Executed live smoke plan "{plan_name}" with {len(plan_items)} keyword entries.',
            ],
        }
        report["report_paths"] = self._write_report(report, normalized_output_prefix)
        return report

    def _build_success_item(
        self,
        run_id: str,
        keyword: str,
        audience: str,
        exclusions: list[str],
        sources: list[str],
        limit_per_source: int,
    ) -> dict[str, Any]:
        report_payload = self._load_artifact_payload(run_id, "source-collection-report")
        complaints_payload = self._load_artifact_payload(run_id, "complaint-records")
        debug_payload = self._load_optional_artifact_payload(run_id, "source-candidates-debug")
        accepted_candidates = 0
        rejected_candidates = 0
        if debug_payload is not None:
            accepted_candidates = sum(1 for item in debug_payload["items"] if item["status"] == "accepted")
            rejected_candidates = sum(1 for item in debug_payload["items"] if item["status"] == "rejected")

        return {
            "run_id": run_id,
            "keyword": keyword,
            "audience": audience,
            "exclusions": exclusions,
            "requested_sources": sources,
            "limit_per_source": limit_per_source,
            "overall_status": "passed",
            "run_status": "running",
            "current_phase": "P02",
            "degraded": bool(report_payload["degraded"]),
            "record_count": int(complaints_payload["items"] and len(complaints_payload["items"]) or 0),
            "successful_sources": list(report_payload["successful_sources"]),
            "failed_sources": list(report_payload["failed_sources"]),
            "accepted_candidates": accepted_candidates,
            "rejected_candidates": rejected_candidates,
            "error_code": "",
            "error_message": "",
            "artifact_paths": self._build_artifact_paths(run_id),
        }

    def _build_failure_item(
        self,
        run_id: str,
        keyword: str,
        audience: str,
        exclusions: list[str],
        sources: list[str],
        limit_per_source: int,
        failure_reason: str,
    ) -> dict[str, Any]:
        detail = self.store.get_run_detail(run_id)
        run = detail.run
        p02 = next((phase for phase in detail.phases if phase.phase_name == "P02"), None)
        phase_detail = p02.detail if p02 is not None else {}
        return {
            "run_id": run_id,
            "keyword": keyword,
            "audience": audience,
            "exclusions": exclusions,
            "requested_sources": sources,
            "limit_per_source": limit_per_source,
            "overall_status": "failed",
            "run_status": run.status,
            "current_phase": run.current_phase,
            "degraded": False,
            "record_count": int(phase_detail.get("record_count", 0)),
            "successful_sources": list(phase_detail.get("successful_sources", [])),
            "failed_sources": list(phase_detail.get("failed_sources", [])),
            "accepted_candidates": 0,
            "rejected_candidates": 0,
            "error_code": run.last_error_code or "",
            "error_message": run.last_error_message or failure_reason,
            "artifact_paths": self._build_artifact_paths(run_id),
        }

    def _artifact_path(self, run_id: str, artifact_name: str, extension: str) -> Path:
        return self.store.root / "data" / "runs" / run_id / "artifacts" / "P02" / f"{artifact_name}.{extension}"

    def _build_artifact_paths(self, run_id: str) -> dict[str, str]:
        complaint_path = self._artifact_path(run_id, "complaint-records", "json")
        report_path = self._artifact_path(run_id, "source-collection-report", "json")
        debug_path = self._artifact_path(run_id, "source-candidates-debug", "json")
        return {
            "complaint_records": str(complaint_path.relative_to(self.store.root)) if complaint_path.exists() else "",
            "source_collection_report": str(report_path.relative_to(self.store.root)) if report_path.exists() else "",
            "source_candidates_debug": str(debug_path.relative_to(self.store.root)) if debug_path.exists() else "",
        }

    def _load_artifact_payload(self, run_id: str, artifact_name: str) -> dict[str, Any]:
        artifact_path = self._artifact_path(run_id, artifact_name, "json")
        if not artifact_path.exists():
            raise RuntimeError(f"missing P02 artifact {artifact_name}.json for {run_id}")
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError(f"P02 artifact {artifact_name}.json must contain a JSON object for {run_id}")
        return payload

    def _load_optional_artifact_payload(self, run_id: str, artifact_name: str) -> dict[str, Any] | None:
        artifact_path = self._artifact_path(run_id, artifact_name, "json")
        if not artifact_path.exists():
            return None
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None

    def _write_report(self, report: dict[str, Any], output_prefix: str) -> dict[str, str]:
        prefix_path = self.store.root / output_prefix
        prefix_path.parent.mkdir(parents=True, exist_ok=True)
        json_path = prefix_path.with_suffix(".json")
        md_path = prefix_path.with_suffix(".md")
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        md_path.write_text(self._render_markdown(report).rstrip() + "\n", encoding="utf-8")
        return {
            "json": str(json_path.relative_to(self.store.root)),
            "md": str(md_path.relative_to(self.store.root)),
        }

    def _render_markdown(self, report: dict[str, Any]) -> str:
        summary = report["summary"]
        lines = [
            "# P02 Live Smoke Batch",
            "",
            f"- Generated At: `{report['generated_at']}`",
            f"- Plan Name: `{report['plan_name']}`",
            f"- Overall Status: `{report['overall_status']}`",
            f"- Total Runs: `{summary['total_runs']}`",
            f"- Passed Runs: `{summary['passed_runs']}`",
            f"- Failed Runs: `{summary['failed_runs']}`",
            f"- Degraded Runs: `{summary['degraded_runs']}`",
            f"- Total Records: `{summary['total_records']}`",
            "",
            "## Notes",
            "",
        ]
        lines.extend(f"- {note}" for note in report["notes"])
        lines.extend(["", "## Results", ""])
        for item in report["items"]:
            lines.extend(
                [
                    f"### {item['keyword']}",
                    "",
                    f"- Run ID: `{item['run_id']}`",
                    f"- Overall Status: `{item['overall_status']}`",
                    f"- Run Status: `{item['run_status']}`",
                    f"- Current Phase: `{item['current_phase']}`",
                    f"- Requested Sources: `{', '.join(item['requested_sources'])}`",
                    f"- Successful Sources: `{', '.join(item['successful_sources']) or 'none'}`",
                    f"- Failed Sources: `{', '.join(item['failed_sources']) or 'none'}`",
                    f"- Degraded: `{item['degraded']}`",
                    f"- Record Count: `{item['record_count']}`",
                    f"- Accepted Candidates: `{item['accepted_candidates']}`",
                    f"- Rejected Candidates: `{item['rejected_candidates']}`",
                    f"- Complaint Records Artifact: `{item['artifact_paths']['complaint_records'] or 'n/a'}`",
                    f"- Source Report Artifact: `{item['artifact_paths']['source_collection_report'] or 'n/a'}`",
                    f"- Debug Artifact: `{item['artifact_paths']['source_candidates_debug'] or 'n/a'}`",
                ]
            )
            if item["error_code"] or item["error_message"]:
                lines.append(f"- Error: `{item['error_code'] or 'n/a'}` {item['error_message']}")
            lines.append("")
        return "\n".join(lines)


def build_fixture_ingestion_service(project_root: Path, store: ControlPlaneStore) -> EvidenceIngestionService:
    return EvidenceIngestionService(store=store, adapters=build_fixture_adapters(project_root))


def build_live_ingestion_service(store: ControlPlaneStore) -> EvidenceIngestionService:
    return EvidenceIngestionService(store=store, adapters=build_live_adapters())


def build_live_smoke_batch_service(
    project_root: Path,
    store: ControlPlaneStore,
    live_service: EvidenceIngestionService | None = None,
) -> LiveSmokeBatchService:
    return LiveSmokeBatchService(project_root=project_root, store=store, live_service=live_service)
