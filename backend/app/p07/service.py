from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from ..execution import build_attempt_execution_service
from ..p02.service import build_fixture_ingestion_service, build_live_ingestion_service
from ..p03.service import build_p03_service
from ..p04.service import build_p04_service
from ..p05.service import build_p05_service
from ..p06.service import build_p06_service
from ..store import ControlPlaneStore, utc_now
from ..template_reconciliation import decision_is_stale_for_template, normalize_requested_phase_for_template
from .contracts import RUNTIME_SMOKE_BATCH_REPORT_SCHEMA_NAME, RUNTIME_SMOKE_BATCH_REPORT_SCHEMA_VERSION
from .runtime_smoke import RuntimeSmokeService


PHASE_ORDER = {"P01": 1, "P02": 2, "P03": 3, "P04": 4, "P05": 5, "P06": 6, "P07": 7}
RUNTIME_SMOKE_REGRESSION_SETS = {
    "sample-keywords": {
        "path": "research/p07-sample-keywords.json",
        "items_key": "samples",
        "run_id_key": "run_id",
        "description": "Fixture-backed sample keyword runs carried through P06/P07.",
    },
    "runtime-smoke-samples": {
        "path": "research/p07-runtime-smoke.json",
        "items_key": "samples",
        "run_id_key": "run_id",
        "description": "Representative generated-app runtime smoke samples, including the extra habit tracker scaffold.",
    },
    "nextjs-supabase-preview": {
        "path": "research/m002-p05-second-template-samples.json",
        "items_key": "samples",
        "run_id_key": "run_id",
        "description": "Preview Next.js + Supabase sample runs promoted into the template-specific release gate baseline.",
    },
}


class P07Service:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def rerun(self, source_run_id: str, target_phase: str = "P06", mode_override: str | None = None) -> dict[str, Any]:
        if target_phase not in PHASE_ORDER:
            raise ValueError(f"unsupported target_phase: {target_phase}")

        source_detail = self.store.get_run_detail(source_run_id)
        source_run = source_detail.run
        effective_target_phase, template_reconciliation = normalize_requested_phase_for_template(
            source_run.constraints,
            target_phase,
            fallback_phase=source_run.current_phase,
        )
        phase_map = {phase.phase_name: phase for phase in source_detail.phases}

        rerun_constraints = dict(source_run.constraints)
        rerun_constraints.pop("template_reconciliation", None)
        rerun_constraints["rerun"] = {
            "source_run_id": source_run_id,
            "target_phase": effective_target_phase,
        }
        replay_run = self.store.create_run(source_run.keyword, rerun_constraints)
        self.store.append_event(
            replay_run.id,
            level="info",
            event_type="rerun-created",
            message=f"Rerun created from {source_run_id} to {effective_target_phase}.",
            detail={
                "source_run_id": source_run_id,
                "target_phase": effective_target_phase,
                **({"template_reconciliation": template_reconciliation} if template_reconciliation is not None else {}),
            },
        )

        detail, attempt = build_attempt_execution_service(self.store).execute_inline(
            replay_run.id,
            lambda _attempt: self._execute_rerun(
                replay_run_id=replay_run.id,
                source_detail=source_detail,
                phase_map=phase_map,
                target_phase=effective_target_phase,
                mode_override=mode_override,
            ),
            trigger="rerun",
            requested_phase=effective_target_phase,
            worker_id="inline-rerun",
            metadata={
                "source_run_id": source_run_id,
                "target_phase": effective_target_phase,
                "mode_override": mode_override or "",
                **({"template_reconciliation": template_reconciliation} if template_reconciliation is not None else {}),
            },
            error_code="rerun_execution_failed",
        )
        detail["attempt"] = attempt.to_dict()
        return detail

    def _execute_rerun(
        self,
        replay_run_id: str,
        source_detail: Any,
        phase_map: dict[str, Any],
        target_phase: str,
        mode_override: str | None,
    ) -> dict[str, Any]:
        if PHASE_ORDER[target_phase] >= PHASE_ORDER["P02"]:
            self._rerun_p02(
                replay_run_id=replay_run_id,
                source_phase_detail=phase_map.get("P02").detail if "P02" in phase_map else {},
                mode_override=mode_override,
            )
        if PHASE_ORDER[target_phase] >= PHASE_ORDER["P03"]:
            build_p03_service(self.project_root, self.store).cluster_run(replay_run_id)
        if PHASE_ORDER[target_phase] >= PHASE_ORDER["P04"]:
            self._rerun_p04(replay_run_id, source_detail)
        if PHASE_ORDER[target_phase] >= PHASE_ORDER["P05"]:
            self._rerun_p05(replay_run_id, source_detail)
        if PHASE_ORDER[target_phase] >= PHASE_ORDER["P06"]:
            build_p06_service(self.project_root, self.store).generate_scaffold(replay_run_id)

        self.store.transition_run(
            replay_run_id,
            status="running",
            current_phase=target_phase,
            message=f"Rerun replay completed through {target_phase}.",
        )
        return self.store.get_run_detail(replay_run_id).to_dict()

    def _rerun_p02(self, replay_run_id: str, source_phase_detail: dict[str, Any], mode_override: str | None) -> None:
        mode = mode_override or str(source_phase_detail.get("mode", "fixture"))
        sources = source_phase_detail.get("sources")
        limit_per_source = int(source_phase_detail.get("limit_per_source", 3))
        if mode == "live":
            asyncio.run(
                build_live_ingestion_service(self.store).ingest_live(
                    replay_run_id,
                    sources=sources if isinstance(sources, list) else None,
                    limit_per_source=limit_per_source,
                )
            )
        else:
            asyncio.run(
                build_fixture_ingestion_service(self.project_root, self.store).ingest_fixture(
                    replay_run_id,
                    sources=sources if isinstance(sources, list) else None,
                    limit_per_source=limit_per_source,
                )
            )

    def _rerun_p04(self, replay_run_id: str, source_detail: Any) -> None:
        p04 = build_p04_service(self.project_root, self.store)
        p04.judge_run(replay_run_id)

        selected = next(
            (
                decision
                for decision in reversed(source_detail.decisions)
                if decision.phase_name == "P04" and decision.decision_key == "selected-opportunity-id"
            ),
            None,
        )
        if selected is not None and selected.decision_value:
            p04.select_opportunity(replay_run_id, selected.decision_value, rationale=selected.rationale)

    def _rerun_p05(self, replay_run_id: str, source_detail: Any) -> None:
        p05 = build_p05_service(self.project_root, self.store)
        p05.generate_scope(replay_run_id)
        excluded = next(
            (
                decision
                for decision in reversed(source_detail.decisions)
                if decision.phase_name == "P05" and decision.decision_key == "excluded-feature-ids"
                and not decision_is_stale_for_template(decision, source_detail.run.constraints)
            ),
            None,
        )
        excluded_ids = [item for item in (excluded.decision_value.split(",") if excluded and excluded.decision_value else []) if item]
        p05.confirm_scope(replay_run_id, excluded_feature_ids=excluded_ids, rationale=excluded.rationale if excluded else None)

    def runtime_smoke(self, run_id: str) -> dict[str, Any]:
        return RuntimeSmokeService(self.project_root, self.store).run(run_id)

    def list_runtime_smoke_regression_sets(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name, config in RUNTIME_SMOKE_REGRESSION_SETS.items():
            source_path = self.store.root / str(config["path"])
            run_ids: list[str] = []
            load_error = ""
            if source_path.exists():
                try:
                    run_ids = self._load_runtime_smoke_regression_set_run_ids(name)
                except ValueError as exc:
                    load_error = str(exc)
            items.append(
                {
                    "name": name,
                    "description": str(config["description"]),
                    "source_path": str(config["path"]),
                    "exists": source_path.exists(),
                    "run_count": len(run_ids),
                    "run_ids": run_ids,
                    "load_error": load_error,
                }
            )
        return items

    def runtime_smoke_batch(
        self,
        run_ids: list[str] | None = None,
        regression_set: str | None = None,
        keyword: str | None = None,
        limit: int = 5,
        write_research_report: bool = False,
    ) -> dict[str, Any]:
        runtime_smoke = RuntimeSmokeService(self.project_root, self.store)
        if regression_set and run_ids:
            raise ValueError("run_ids and regression_set are mutually exclusive for runtime smoke batch")
        if regression_set and keyword:
            raise ValueError("keyword and regression_set are mutually exclusive for runtime smoke batch")

        requested_run_ids = self._normalize_run_ids(run_ids)
        regression_set_name = (regression_set or "").strip()
        regression_set_source = ""
        notes: list[str] = []
        if regression_set_name:
            requested_run_ids = self._load_runtime_smoke_regression_set_run_ids(regression_set_name)
            regression_set_source = str(RUNTIME_SMOKE_REGRESSION_SETS[regression_set_name]["path"])
            notes.append(
                f'Loaded regression set "{regression_set_name}" from {regression_set_source} with {len(requested_run_ids)} run ids.'
            )

        selected_runs, items, notes = self._resolve_runtime_smoke_targets(
            runtime_smoke=runtime_smoke,
            run_ids=requested_run_ids,
            keyword=keyword,
            limit=limit,
            notes=notes,
        )
        if not selected_runs and not items:
            raise ValueError("no eligible runs found for runtime smoke batch")

        for requested_index, run in selected_runs:
            try:
                result = self.runtime_smoke(run.id)
            except Exception as exc:
                items.append(self._build_failed_runtime_smoke_item(run, str(exc), index=requested_index))
                continue
            items.append(self._build_runtime_smoke_item(run, result, index=requested_index))

        items.sort(key=lambda item: item["requested_index"])
        for item in items:
            item.pop("requested_index", None)

        passed_runs = sum(1 for item in items if item["overall_status"] == "passed")
        failed_runs = len(items) - passed_runs
        overall_status = "passed" if items and failed_runs == 0 else "failed"

        report = {
            "schema": RUNTIME_SMOKE_BATCH_REPORT_SCHEMA_NAME,
            "schema_version": RUNTIME_SMOKE_BATCH_REPORT_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "overall_status": overall_status,
            "selection": {
                "requested_run_ids": requested_run_ids,
                "regression_set": regression_set_name,
                "regression_set_source": regression_set_source,
                "keyword_filter": keyword or "",
                "limit": max(1, int(limit)),
                "selected_run_ids": [run.id for _requested_index, run in selected_runs],
            },
            "summary": {
                "total_runs": len(items),
                "passed_runs": passed_runs,
                "failed_runs": failed_runs,
            },
            "items": items,
            "notes": notes,
        }

        if write_research_report:
            report["research_report_paths"] = self._write_runtime_smoke_batch_report(report)

        return report

    def _normalize_run_ids(self, run_ids: list[str] | None) -> list[str]:
        seen: set[str] = set()
        normalized: list[str] = []
        for run_id in run_ids or []:
            value = str(run_id).strip()
            if not value or value in seen:
                continue
            seen.add(value)
            normalized.append(value)
        return normalized

    def _resolve_runtime_smoke_targets(
        self,
        runtime_smoke: RuntimeSmokeService,
        run_ids: list[str],
        keyword: str | None,
        limit: int,
        notes: list[str] | None = None,
    ) -> tuple[list[tuple[int, Any]], list[dict[str, Any]], list[str]]:
        normalized_limit = max(1, int(limit))
        items: list[dict[str, Any]] = []
        runtime_notes = list(notes or [])

        if run_ids:
            selected_runs: list[tuple[int, Any]] = []
            for index, run_id in enumerate(run_ids):
                run = self.store.get_run(run_id)
                if run is None:
                    items.append(
                        {
                            "run_id": run_id,
                            "keyword": "",
                            "current_phase": "",
                            "overall_status": "failed",
                            "generated_at": utc_now(),
                            "requested_index": index,
                            "failure_reason": "run not found",
                            "write_smoke_status": "failed",
                            "report_path": "",
                            "product_name": "",
                        }
                    )
                    continue
                if not runtime_smoke.has_scaffold_output(run.id):
                    items.append(self._build_failed_runtime_smoke_item(run, "P06 scaffold output is unavailable", index=index))
                    continue
                selected_runs.append((index, run))
            return selected_runs, items, runtime_notes

        selected_runs: list[tuple[int, Any]] = []
        keyword_filter = (keyword or "").strip().lower()
        skipped_without_scaffold = 0
        selected_index = 0
        for run in self.store.list_runs():
            if keyword_filter and keyword_filter not in run.keyword.lower():
                continue
            if not runtime_smoke.has_scaffold_output(run.id):
                skipped_without_scaffold += 1
                continue
            selected_runs.append((selected_index, run))
            selected_index += 1
            if len(selected_runs) >= normalized_limit:
                break

        if keyword_filter:
            runtime_notes.append(f'Auto-selected up to {normalized_limit} scaffolded runs matching keyword filter "{keyword_filter}".')
        else:
            runtime_notes.append(f"Auto-selected up to {normalized_limit} most recent scaffolded runs.")
        if skipped_without_scaffold:
            runtime_notes.append(f"Skipped {skipped_without_scaffold} runs without scaffold output.")
        return selected_runs, items, runtime_notes

    def _load_runtime_smoke_regression_set_run_ids(self, regression_set: str) -> list[str]:
        if regression_set not in RUNTIME_SMOKE_REGRESSION_SETS:
            supported = ", ".join(sorted(RUNTIME_SMOKE_REGRESSION_SETS))
            raise ValueError(f"unsupported regression_set: {regression_set}; supported values: {supported}")

        config = RUNTIME_SMOKE_REGRESSION_SETS[regression_set]
        source_path = self.store.root / str(config["path"])
        if not source_path.exists():
            raise ValueError(f"regression_set source is unavailable: {config['path']}")

        payload = json.loads(source_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"regression_set source must contain a JSON object: {config['path']}")
        items = payload.get(str(config["items_key"]))
        if not isinstance(items, list):
            raise ValueError(f"regression_set source missing list '{config['items_key']}': {config['path']}")

        run_ids: list[str] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            run_id = str(item.get(str(config["run_id_key"]), "")).strip()
            if not run_id or run_id in seen:
                continue
            seen.add(run_id)
            run_ids.append(run_id)
        if not run_ids:
            raise ValueError(f"regression_set source did not resolve any run ids: {config['path']}")
        return run_ids

    def _build_runtime_smoke_item(self, run: Any, result: dict[str, Any], index: int) -> dict[str, Any]:
        runtime_report = result["runtime_smoke_report"]
        manifest = runtime_report.get("backend", {}).get("manifest", {})
        write_smoke = runtime_report.get("backend", {}).get("write_smoke", {})
        report_path = self.store.root / "data" / "runs" / run.id / "artifacts" / "P07" / "runtime-smoke-report.json"
        return {
            "run_id": run.id,
            "keyword": run.keyword,
            "current_phase": run.current_phase,
            "overall_status": result["overall_status"],
            "generated_at": runtime_report.get("generated_at", ""),
            "requested_index": index,
            "product_name": manifest.get("product_name", ""),
            "write_smoke_status": write_smoke.get("status", "pending"),
            "failure_reason": runtime_report.get("failure_reason", ""),
            "report_path": str(report_path.relative_to(self.store.root)) if report_path.exists() else "",
        }

    def _build_failed_runtime_smoke_item(self, run: Any, failure_reason: str, index: int | None = None) -> dict[str, Any]:
        report_path = self.store.root / "data" / "runs" / run.id / "artifacts" / "P07" / "runtime-smoke-report.json"
        return {
            "run_id": run.id,
            "keyword": run.keyword,
            "current_phase": run.current_phase,
            "overall_status": "failed",
            "generated_at": utc_now(),
            "requested_index": index if index is not None else 0,
            "product_name": "",
            "write_smoke_status": "failed",
            "failure_reason": failure_reason,
            "report_path": str(report_path.relative_to(self.store.root)) if report_path.exists() else "",
        }

    def _write_runtime_smoke_batch_report(self, report: dict[str, Any]) -> dict[str, str]:
        research_root = self.store.root / "research"
        research_root.mkdir(parents=True, exist_ok=True)
        regression_set = str(report.get("selection", {}).get("regression_set", "")).strip()
        basename = "p07-runtime-smoke-batch"
        if regression_set and regression_set != "sample-keywords":
            basename = f"p07-runtime-smoke-{regression_set}"
        json_path = research_root / f"{basename}.json"
        md_path = research_root / f"{basename}.md"
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        md_path.write_text(self._render_runtime_smoke_batch_markdown(report), encoding="utf-8")
        return {
            "json": str(json_path.relative_to(self.store.root)),
            "md": str(md_path.relative_to(self.store.root)),
        }

    def _render_runtime_smoke_batch_markdown(self, report: dict[str, Any]) -> str:
        selection = report["selection"]
        summary = report["summary"]
        lines = [
            "# P07 Runtime Smoke Batch",
            "",
            f"- Generated At: `{report['generated_at']}`",
            f"- Overall Status: `{report['overall_status']}`",
            f"- Total Runs: `{summary['total_runs']}`",
            f"- Passed Runs: `{summary['passed_runs']}`",
            f"- Failed Runs: `{summary['failed_runs']}`",
            "",
            "## Selection",
            "",
            f"- Requested Run IDs: `{', '.join(selection['requested_run_ids']) or 'auto-select'}`",
            f"- Regression Set: `{selection['regression_set'] or 'none'}`",
            f"- Regression Set Source: `{selection['regression_set_source'] or 'n/a'}`",
            f"- Keyword Filter: `{selection['keyword_filter'] or 'none'}`",
            f"- Limit: `{selection['limit']}`",
            f"- Selected Run IDs: `{', '.join(selection['selected_run_ids']) or 'none'}`",
        ]
        if report["notes"]:
            lines.extend(["", "## Notes", ""])
            lines.extend(f"- {note}" for note in report["notes"])
        lines.extend(["", "## Results", ""])
        for item in report["items"]:
            lines.extend(
                [
                    f"### {item['keyword'] or 'Unknown Run'}",
                    "",
                    f"- Run ID: `{item['run_id']}`",
                    f"- Current Phase: `{item['current_phase'] or 'unknown'}`",
                    f"- Overall Status: `{item['overall_status']}`",
                    f"- Product Name: `{item['product_name'] or 'n/a'}`",
                    f"- Generated At: `{item['generated_at'] or 'n/a'}`",
                    f"- Report Path: `{item['report_path'] or 'n/a'}`",
                ]
            )
            if item.get("failure_reason"):
                lines.append(f"- Failure Reason: `{item['failure_reason']}`")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def build_p07_service(project_root: Path, store: ControlPlaneStore) -> P07Service:
    return P07Service(project_root=project_root, store=store)
