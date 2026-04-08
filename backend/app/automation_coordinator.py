from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from .automation import resolve_automation_settings
from .p02.service import build_fixture_ingestion_service, build_live_ingestion_service
from .p03.service import build_p03_service
from .p04.service import build_p04_service
from .p05.service import build_p05_service
from .p06.service import build_p06_service
from .store import ControlPlaneStore, utc_now
from .template_gate import template_generation_gate_reason
from .template_reconciliation import artifact_is_stale_for_template

AUTOMATION_AUDIT_SCHEMA_NAME = "automation-audit-log"
AUTOMATION_AUDIT_SCHEMA_VERSION = "1.0.0"
AUTOMATION_AUDIT_PHASE = "P01"
AUTOMATION_AUDIT_ARTIFACT_NAME = "automation-audit-log"


class AutomationCoordinatorService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def drive_run(self, run_id: str, *, max_steps: int = 10) -> dict[str, Any]:
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")

        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        started_at = time.monotonic()
        drive_started_at = utc_now()
        decisions: list[dict[str, Any]] = []
        executed_steps = 0
        summary_action = "stopped"
        summary_reason = ""

        while executed_steps < max_steps:
            detail = self.store.get_run_detail(run_id)
            automation = resolve_automation_settings(detail.run.constraints, current_phase=detail.run.current_phase)

            guardrail_decision = self._guardrail_decision(detail, automation, started_at=started_at)
            if guardrail_decision is not None:
                finalized = self._finalize_decision(
                    guardrail_decision,
                    before_detail=detail,
                    step_index=len(decisions) + 1,
                )
                decisions.append(finalized)
                self._append_automation_event(run_id, finalized)
                summary_action = finalized["status"]
                summary_reason = finalized["reason"]
                break

            next_step = self._next_step(detail, automation)
            if next_step["status"] != "execute":
                finalized = self._finalize_decision(
                    next_step,
                    before_detail=detail,
                    step_index=len(decisions) + 1,
                )
                decisions.append(finalized)
                self._append_automation_event(run_id, finalized)
                summary_action = finalized["status"]
                summary_reason = finalized["reason"]
                break

            execution_result = self._execute_step(run_id, next_step)
            updated_detail = self.store.get_run_detail(run_id)
            decision = self._finalize_decision(
                {
                    **next_step,
                    "status": "executed",
                    "reason": execution_result.get("reason", ""),
                    "artifact_names": execution_result.get("artifact_names", []),
                    "completed_at": utc_now(),
                    **(
                        {"degradation": execution_result["degradation"]}
                        if execution_result.get("degradation") is not None
                        else {}
                    ),
                },
                before_detail=detail,
                after_detail=updated_detail,
                step_index=len(decisions) + 1,
            )
            decisions.append(decision)
            self._append_automation_event(run_id, decision)
            executed_steps += 1
        else:
            summary_action = "max_steps_reached"
            summary_reason = "automation coordinator reached max_steps before a terminal decision"

        finished_at = utc_now()
        final_run = self.store.get_run(run_id)
        if final_run is None:
            raise RuntimeError(f"run disappeared during automation drive: {run_id}")
        automation_settings = resolve_automation_settings(final_run.constraints, current_phase=final_run.current_phase)
        summary = {
            "overall_action": summary_action,
            "reason": summary_reason,
            "executed_steps": executed_steps,
            "final_phase": final_run.current_phase,
            "final_status": final_run.status,
            "max_steps": max_steps,
        }
        audit_payload = self._build_audit_payload(
            run_id,
            started_at=drive_started_at,
            finished_at=finished_at,
            max_steps=max_steps,
            automation=automation_settings,
            summary=summary,
            decisions=decisions,
        )
        audit_artifacts = self._save_audit_artifacts(run_id, audit_payload)
        return {
            "run": final_run.to_dict(),
            "automation": automation_settings,
            "summary": summary,
            "decisions": decisions,
            "audit_artifacts": [artifact.to_dict() for artifact in audit_artifacts],
        }

    def _build_audit_payload(
        self,
        run_id: str,
        *,
        started_at: str,
        finished_at: str,
        max_steps: int,
        automation: dict[str, Any],
        summary: dict[str, Any],
        decisions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        attempts = self.store.list_run_attempts(run_id)
        latest_attempt = attempts[-1] if attempts else None
        return {
            "schema": AUTOMATION_AUDIT_SCHEMA_NAME,
            "schema_version": AUTOMATION_AUDIT_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": finished_at,
            "started_at": started_at,
            "finished_at": finished_at,
            "drive_request": {
                "source": "automation-drive",
                "max_steps": max_steps,
            },
            "automation": automation,
            "summary": summary,
            "decision_counts": self._decision_counts(decisions),
            "attempt_summary": {
                "total_attempts": len(attempts),
                "retry_attempts": sum(1 for attempt in attempts if attempt.trigger == "retry"),
                "latest_attempt_id": latest_attempt.id if latest_attempt is not None else "",
                "latest_attempt_status": latest_attempt.status if latest_attempt is not None else "",
            },
            "decisions": decisions,
        }

    def _save_audit_artifacts(self, run_id: str, payload: dict[str, Any]) -> list[Any]:
        json_artifact = self.store.save_artifact(
            run_id=run_id,
            phase_name=AUTOMATION_AUDIT_PHASE,
            artifact_name=AUTOMATION_AUDIT_ARTIFACT_NAME,
            format_name="json",
            content=payload,
            schema_name=AUTOMATION_AUDIT_SCHEMA_NAME,
            schema_version=AUTOMATION_AUDIT_SCHEMA_VERSION,
        )
        markdown_artifact = self.store.save_artifact(
            run_id=run_id,
            phase_name=AUTOMATION_AUDIT_PHASE,
            artifact_name=AUTOMATION_AUDIT_ARTIFACT_NAME,
            format_name="md",
            content=self._render_audit_markdown(payload),
            schema_name=AUTOMATION_AUDIT_SCHEMA_NAME,
            schema_version=AUTOMATION_AUDIT_SCHEMA_VERSION,
        )
        self.store.append_event(
            run_id,
            level="info",
            event_type="automation-audit-written",
            message="Automation audit artifact updated.",
            detail={
                "artifact_name": AUTOMATION_AUDIT_ARTIFACT_NAME,
                "phase": AUTOMATION_AUDIT_PHASE,
                "generated_at": payload["generated_at"],
                "summary": payload["summary"],
                "decision_counts": payload["decision_counts"],
            },
        )
        return [json_artifact, markdown_artifact]

    def _render_audit_markdown(self, payload: dict[str, Any]) -> str:
        automation = payload["automation"]
        guardrails = automation["guardrails"]
        approval_policy = automation["approval_policy"]
        lines = [
            "# Automation Audit Log",
            "",
            f"- Run ID: `{payload['run_id']}`",
            f"- Generated At: `{payload['generated_at']}`",
            f"- Started At: `{payload['started_at']}`",
            f"- Finished At: `{payload['finished_at']}`",
            f"- Overall Action: `{payload['summary']['overall_action']}`",
            f"- Reason: {payload['summary']['reason']}",
            f"- Executed Steps: `{payload['summary']['executed_steps']}` / max `{payload['summary']['max_steps']}`",
            f"- Final Run State: `{payload['summary']['final_phase']}` / `{payload['summary']['final_status']}`",
            "",
            "## Automation Settings",
            "",
            f"- Mode: `{automation['mode']}`",
            f"- Required Approval Phases: `{', '.join(approval_policy['required_phases']) or 'none'}`",
            (
                "- Guardrails: "
                f"llm_token_budget=`{guardrails['llm_token_budget']}`, "
                f"usd_budget=`{guardrails['usd_budget']}`, "
                f"timeout_seconds=`{guardrails['timeout_seconds']}`, "
                f"max_retry_attempts=`{guardrails['max_retry_attempts']}`, "
                f"degrade_strategy=`{guardrails['degrade_strategy']}`"
            ),
            "",
            "## Decision Counts",
            "",
        ]
        for status, count in sorted(payload["decision_counts"].items()):
            lines.append(f"- `{status}`: {count}")

        lines.extend(["", "## Decisions", ""])
        decisions = payload["decisions"]
        if not decisions:
            lines.append("- No decisions recorded.")
            return "\n".join(lines)

        for decision in decisions:
            lines.extend(
                [
                    f"### {decision['step_index']}. {decision['phase']} · {decision['action']}",
                    "",
                    f"- Status: `{decision['status']}`",
                    f"- Reason: {decision['reason']}",
                    (
                        "- Run State: "
                        f"`{decision['current_phase_before']}` / `{decision['run_status_before']}`"
                        f" -> `{decision['current_phase_after']}` / `{decision['run_status_after']}`"
                    ),
                    f"- Completed At: `{decision['completed_at']}`",
                ]
            )
            artifact_names = decision.get("artifact_names") or []
            if artifact_names:
                lines.append(f"- Artifacts: `{', '.join(artifact_names)}`")
            degradation = decision.get("degradation")
            if isinstance(degradation, dict):
                lines.append(f"- Degradation: `{json.dumps(degradation, ensure_ascii=False)}`")
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _decision_counts(decisions: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for decision in decisions:
            status = str(decision.get("status", "unknown"))
            counts[status] = counts.get(status, 0) + 1
        return counts

    @staticmethod
    def _finalize_decision(
        decision: dict[str, Any],
        *,
        before_detail,
        after_detail=None,
        step_index: int,
    ) -> dict[str, Any]:
        effective_after = after_detail or before_detail
        return {
            **decision,
            "step_index": step_index,
            "current_phase_before": before_detail.run.current_phase,
            "run_status_before": before_detail.run.status,
            "current_phase_after": effective_after.run.current_phase,
            "run_status_after": effective_after.run.status,
        }

    def _guardrail_decision(
        self,
        detail,
        automation: dict[str, Any],
        *,
        started_at: float,
    ) -> dict[str, Any] | None:
        guardrails = automation["guardrails"]
        retry_attempts = [
            attempt
            for attempt in self.store.list_run_attempts(detail.run.id)
            if attempt.trigger == "retry"
        ]
        if len(retry_attempts) > int(guardrails["max_retry_attempts"]):
            return {
                "phase": detail.run.current_phase,
                "action": "guardrail:max_retry_attempts",
                "status": "guardrail_blocked",
                "reason": f"retry count {len(retry_attempts)} exceeds max_retry_attempts {guardrails['max_retry_attempts']}",
                "guardrails": guardrails,
                "completed_at": utc_now(),
            }

        elapsed_seconds = time.monotonic() - started_at
        if elapsed_seconds >= int(guardrails["timeout_seconds"]):
            return {
                "phase": detail.run.current_phase,
                "action": "guardrail:timeout_seconds",
                "status": "guardrail_blocked",
                "reason": f"elapsed time {elapsed_seconds:.2f}s exceeds timeout_seconds {guardrails['timeout_seconds']}",
                "guardrails": guardrails,
                "completed_at": utc_now(),
            }
        return None

    def _next_step(self, detail, automation: dict[str, Any]) -> dict[str, Any]:
        phase_map = {phase.phase_name: phase for phase in detail.phases}
        artifacts = detail.artifacts
        required_phases = set(automation["approval_policy"]["required_phases"])
        guardrails = automation["guardrails"]

        if phase_map["P02"].status != "completed" or not self._has_artifact(artifacts, "P02", "complaint-records", detail.run.constraints):
            if "P02" in required_phases:
                return self._approval_decision("P02", "run_p02", "P02 requires approval before ingestion.", guardrails)
            return self._execute_decision("P02", "run_p02", "P02 ingestion can auto-advance.", guardrails)

        if phase_map["P03"].status != "completed" or not self._has_artifact(artifacts, "P03", "pain-points", detail.run.constraints):
            if "P03" in required_phases:
                return self._approval_decision("P03", "run_p03", "P03 requires approval before clustering.", guardrails)
            return self._execute_decision("P03", "run_p03", "P03 clustering can auto-advance.", guardrails)

        if not self._has_artifact(artifacts, "P04", "opportunity-report", detail.run.constraints):
            return self._execute_decision("P04", "generate_opportunity_report", "P04 report generation can proceed.", guardrails)

        if not self._has_artifact(artifacts, "P04", "selected-opportunity", detail.run.constraints):
            if "P04" in required_phases:
                return self._approval_decision("P04", "select_opportunity", "P04 is awaiting opportunity selection approval.", guardrails)
            return self._execute_decision("P04", "select_opportunity", "P04 selection can auto-advance.", guardrails)

        p05_feature_map = self._load_artifact_payload(detail.run.id, "P05", "feature-map")
        if p05_feature_map is None:
            return self._execute_decision("P05", "generate_scope", "P05 scope generation can proceed.", guardrails)

        if str(p05_feature_map.get("scope_status", "")) != "confirmed":
            if "P05" in required_phases:
                return self._approval_decision("P05", "confirm_scope", "P05 is awaiting scope confirmation approval.", guardrails)
            return self._execute_decision("P05", "confirm_scope", "P05 confirmation can auto-advance.", guardrails)

        template_gate_reason = template_generation_gate_reason(detail.run, phase_name="P06 scaffold generation")
        if template_gate_reason is not None:
            return {
                "phase": "P06",
                "action": "guardrail:template_generation_status",
                "status": "guardrail_blocked",
                "reason": template_gate_reason,
                "guardrails": guardrails,
                "completed_at": utc_now(),
            }

        if phase_map["P06"].status != "completed" or not self._has_artifact(artifacts, "P06", "validation-report", detail.run.constraints):
            if "P06" in required_phases:
                return self._approval_decision("P06", "generate_scaffold", "P06 requires approval before scaffold generation.", guardrails)
            return self._execute_decision("P06", "generate_scaffold", "P06 scaffold generation can auto-advance.", guardrails)

        return {
            "phase": "P06",
            "action": "stop_after_p06",
            "status": "stopped",
            "reason": "automation coordinator currently stops after P06; P07 runtime smoke remains manual",
            "guardrails": guardrails,
            "completed_at": utc_now(),
        }

    def _execute_step(self, run_id: str, decision: dict[str, Any]) -> dict[str, Any]:
        action = decision["action"]
        if action == "run_p02":
            result = self._execute_p02(run_id, decision["guardrails"])
            response = {
                "reason": f"P02 {result['mode']} ingestion executed.",
                "artifact_names": ["complaint-records", "source-collection-report"],
            }
            if result.get("degradation") is not None:
                response["reason"] = "P02 live ingestion degraded to fixture fallback after live collection failure."
                response["degradation"] = result["degradation"]
            return response
        if action == "run_p03":
            build_p03_service(self.project_root, self.store).cluster_run(run_id)
            return {"reason": "P03 clustering executed.", "artifact_names": ["pain-points"]}
        if action == "generate_opportunity_report":
            build_p04_service(self.project_root, self.store).judge_run(run_id)
            return {"reason": "P04 opportunity report generated.", "artifact_names": ["opportunity-report"]}
        if action == "select_opportunity":
            opportunity_id = self._top_opportunity_id(run_id)
            build_p04_service(self.project_root, self.store).select_opportunity(
                run_id,
                opportunity_id,
                rationale="Auto-selected by automation coordinator.",
            )
            return {
                "reason": f"P04 auto-selected {opportunity_id}.",
                "artifact_names": ["selected-opportunity"],
            }
        if action == "generate_scope":
            build_p05_service(self.project_root, self.store).generate_scope(run_id)
            return {"reason": "P05 scope generated.", "artifact_names": ["feature-map", "prd"]}
        if action == "confirm_scope":
            build_p05_service(self.project_root, self.store).confirm_scope(
                run_id,
                excluded_feature_ids=[],
                rationale="Auto-confirmed by automation coordinator.",
            )
            return {"reason": "P05 scope auto-confirmed.", "artifact_names": ["feature-map", "prd"]}
        if action == "generate_scaffold":
            build_p06_service(self.project_root, self.store).generate_scaffold(run_id)
            return {"reason": "P06 scaffold generated.", "artifact_names": ["validation-report"]}
        raise ValueError(f"unsupported automation action: {action}")

    def _execute_p02(self, run_id: str, guardrails: dict[str, Any]) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        constraints = run.constraints
        live_plan = constraints.get("live_smoke_plan")
        p02_execution = constraints.get("p02_execution")
        execution_plan = p02_execution if isinstance(p02_execution, dict) else {}
        sources = execution_plan.get("sources") or (live_plan.get("sources") if isinstance(live_plan, dict) else None)
        limit_per_source = int(
            execution_plan.get("limit_per_source")
            or (live_plan.get("limit_per_source") if isinstance(live_plan, dict) else 3)
            or 3
        )
        mode = str(execution_plan.get("mode") or ("live" if isinstance(live_plan, dict) else "fixture"))
        degrade_strategy = str(guardrails["degrade_strategy"])

        if mode == "live":
            try:
                asyncio.run(
                    build_live_ingestion_service(self.store).ingest_live(
                        run_id,
                        sources=sources if isinstance(sources, list) else None,
                        limit_per_source=limit_per_source,
                    )
                )
                return {"mode": "live"}
            except Exception as exc:
                if degrade_strategy == "strict":
                    raise
                asyncio.run(
                    build_fixture_ingestion_service(self.project_root, self.store).ingest_fixture(
                        run_id,
                        sources=sources if isinstance(sources, list) else None,
                        limit_per_source=limit_per_source,
                    )
                )
                return {
                    "mode": "fixture-fallback",
                    "degradation": {
                        "strategy": degrade_strategy,
                        "from_mode": "live",
                        "to_mode": "fixture",
                        "reason": str(exc),
                    },
                }

        asyncio.run(
            build_fixture_ingestion_service(self.project_root, self.store).ingest_fixture(
                run_id,
                sources=sources if isinstance(sources, list) else None,
                limit_per_source=limit_per_source,
            )
        )
        return {"mode": "fixture"}

    def _top_opportunity_id(self, run_id: str) -> str:
        payload = self._load_artifact_payload(run_id, "P04", "opportunity-report")
        if payload is None:
            raise RuntimeError("missing P04 opportunity-report for auto selection")
        opportunities = payload.get("opportunities")
        if not isinstance(opportunities, list) or not opportunities:
            raise RuntimeError("P04 opportunity-report has no opportunities to select")
        top = opportunities[0]
        opportunity_id = top.get("opportunity_id")
        if not isinstance(opportunity_id, str) or not opportunity_id:
            raise RuntimeError("P04 opportunity-report top item is missing opportunity_id")
        return opportunity_id

    def _load_artifact_payload(self, run_id: str, phase_name: str, artifact_name: str) -> dict[str, Any] | None:
        detail = self.store.get_run_detail(run_id)
        artifact = next(
            (
                item
                for item in reversed(detail.artifacts)
                if item.phase_name == phase_name and item.artifact_name == artifact_name and item.format == "json"
                and not artifact_is_stale_for_template(item, detail.run.constraints)
            ),
            None,
        )
        if artifact is None:
            return None
        payload = json.loads((self.store.root / artifact.path).read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _has_artifact(artifacts: list[Any], phase_name: str, artifact_name: str, constraints: dict[str, Any] | None = None) -> bool:
        return any(
            artifact.phase_name == phase_name
            and artifact.artifact_name == artifact_name
            and artifact.format == "json"
            and not artifact_is_stale_for_template(artifact, constraints)
            for artifact in artifacts
        )

    @staticmethod
    def _approval_decision(phase: str, action: str, reason: str, guardrails: dict[str, Any]) -> dict[str, Any]:
        return {
            "phase": phase,
            "action": action,
            "status": "approval_required",
            "reason": reason,
            "guardrails": guardrails,
            "completed_at": utc_now(),
        }

    @staticmethod
    def _execute_decision(phase: str, action: str, reason: str, guardrails: dict[str, Any]) -> dict[str, Any]:
        return {
            "phase": phase,
            "action": action,
            "status": "execute",
            "reason": reason,
            "guardrails": guardrails,
            "completed_at": utc_now(),
        }

    def _append_automation_event(self, run_id: str, decision: dict[str, Any]) -> None:
        status = str(decision["status"])
        self.store.append_event(
            run_id,
            level="info" if status in {"execute", "executed", "approval_required", "stopped"} else "warning",
            event_type="automation-decision",
            message=f"Automation {status} for {decision['phase']}::{decision['action']}.",
            detail=decision,
        )


def build_automation_coordinator_service(project_root: Path, store: ControlPlaneStore) -> AutomationCoordinatorService:
    return AutomationCoordinatorService(project_root, store)
