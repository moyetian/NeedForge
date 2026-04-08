from __future__ import annotations

import json
from typing import Any

from .localization import localized_text
from .store import ControlPlaneStore, utc_now
from .template_registry import get_template_definition, list_template_definitions
from .template_smoke_gate import get_template_smoke_gate_plan

TEMPLATE_RELEASE_GATE_SCHEMA_NAME = "template-release-gate"
TEMPLATE_RELEASE_GATE_SCHEMA_VERSION = "1.0.0"

def _read_nested(payload: dict[str, Any], dotted_key: str) -> Any:
    current: Any = payload
    for part in dotted_key.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


class TemplateReleaseGateService:
    def __init__(self, store: ControlPlaneStore) -> None:
        self.store = store

    def list_release_gates(self) -> list[dict[str, Any]]:
        return [self.get_release_gate(item.template_id) for item in list_template_definitions()]

    def get_release_gate(self, template_id: str) -> dict[str, Any]:
        template = get_template_definition(template_id)
        if template is None:
            raise KeyError(f"template not found: {template_id}")

        smoke_gate = get_template_smoke_gate_plan(template.template_id)
        stages = [
            self._build_stage(template.template_id, stage)
            for stage in (smoke_gate.stages if smoke_gate is not None else ())
        ]
        overall_status = self._overall_status(template.generation_status, stages)
        return {
            "schema": TEMPLATE_RELEASE_GATE_SCHEMA_NAME,
            "schema_version": TEMPLATE_RELEASE_GATE_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "template_id": template.template_id,
            "template": {
                "template_id": template.template_id,
                "name": template.name,
                "name_localized": template.name_localized.to_dict(),
                "lifecycle": template.lifecycle,
                "generation_status": template.generation_status,
            },
            "overall_status": overall_status,
            "required_gate_count": len(stages),
            "passed_gate_count": len([stage for stage in stages if stage["status"] == "passed"]),
            "stages": stages,
        }

    def _build_stage(self, template_id: str, stage_config: Any) -> dict[str, Any]:
        stage_name = stage_config.stage_name_localized
        source_type = str(stage_config.gate_type)
        if stage_config.status == "planned":
            return {
                "stage_id": stage_config.stage_id,
                "stage_name": stage_config.stage_name,
                "stage_name_localized": stage_name.to_dict(),
                "source_type": source_type,
                "baseline_name": "",
                "report_path": "",
                "exists": False,
                "status": "planned",
                "expected_overall_status": "passed",
                "actual_overall_status": "",
                "summary": {},
                "notes": list(stage_config.notes),
                "notes_localized": [item.to_dict() for item in stage_config.notes_localized],
            }

        report_path = self.store.root / str(stage_config.report_path)
        if not report_path.exists():
            return {
                "stage_id": stage_config.stage_id,
                "stage_name": stage_config.stage_name,
                "stage_name_localized": stage_name.to_dict(),
                "source_type": source_type,
                "baseline_name": stage_config.baseline_name,
                "report_path": str(stage_config.report_path),
                "exists": False,
                "status": "missing",
                "expected_overall_status": "passed",
                "actual_overall_status": "",
                "summary": {},
                "notes": [f"Expected release gate report for template `{template_id}` is missing."],
                "notes_localized": [localized_text(
                    f"Expected release gate report for template `{template_id}` is missing.",
                    f"模板 `{template_id}` 缺少预期的 release gate 报告。",
                ).to_dict()],
            }

        payload = json.loads(report_path.read_text(encoding="utf-8"))
        actual_baseline = _read_nested(payload, str(stage_config.expected_key))
        actual_status = str(payload.get("overall_status", "unknown"))
        summary = payload.get("summary", {})
        status = "passed"
        notes: list[str] = []
        notes_localized: list[dict[str, str]] = []
        if actual_baseline != stage_config.expected_value:
            status = "mismatch"
            message = (
                f"Expected baseline `{stage_config.expected_value}` but found `{actual_baseline}` in "
                f"{stage_config.report_path}."
            )
            notes.append(message)
            notes_localized.append(localized_text(message, message).to_dict())
        elif actual_status != "passed":
            status = "failed"
            message = (
                f"Release gate report `{stage_config.report_path}` is present but overall_status is `{actual_status}`."
            )
            notes.append(message)
            notes_localized.append(localized_text(message, message).to_dict())

        source_notes = payload.get("notes", [])
        if isinstance(source_notes, list):
            notes.extend([item for item in source_notes if isinstance(item, str)])

        return {
            "stage_id": stage_config.stage_id,
            "stage_name": stage_config.stage_name,
            "stage_name_localized": stage_name.to_dict(),
            "source_type": source_type,
            "baseline_name": stage_config.baseline_name,
            "report_path": str(stage_config.report_path),
            "exists": True,
            "status": status,
            "expected_overall_status": "passed",
            "actual_overall_status": actual_status,
            "summary": summary if isinstance(summary, dict) else {},
            "notes": notes,
            "notes_localized": notes_localized,
        }

    @staticmethod
    def _overall_status(generation_status: str, stages: list[dict[str, Any]]) -> str:
        if generation_status != "available":
            return "planned"
        if not stages:
            return "missing"
        if any(stage["status"] == "planned" for stage in stages):
            return "planned"
        if any(stage["status"] == "failed" for stage in stages):
            return "failed"
        if any(stage["status"] == "mismatch" for stage in stages):
            return "mismatch"
        if any(stage["status"] == "missing" for stage in stages):
            return "missing"
        if all(stage["status"] == "passed" for stage in stages):
            return "passed"
        return "unknown"
