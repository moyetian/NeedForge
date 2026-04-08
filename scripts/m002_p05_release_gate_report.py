#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.release_gate import TemplateReleaseGateService  # noqa: E402
from app.store import ControlPlaneStore, utc_now  # noqa: E402

OUTPUT_PREFIX = ROOT / "research" / "m002-p05-release-gate-report"
SECOND_TEMPLATE_SAMPLE_REPORT = ROOT / "research" / "m002-p05-second-template-samples.json"


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else None


def build_payload() -> dict[str, Any]:
    store = ControlPlaneStore(ROOT)
    release_gate_items = TemplateReleaseGateService(store).list_release_gates()
    second_template_samples = load_json(SECOND_TEMPLATE_SAMPLE_REPORT) or {}
    templates: list[dict[str, Any]] = []
    open_gaps: list[str] = []
    for item in release_gate_items:
        template_id = item["template_id"]
        stages = item["stages"]
        templates.append(
            {
                "template_id": template_id,
                "overall_status": item["overall_status"],
                "passed_gate_count": item["passed_gate_count"],
                "required_gate_count": item["required_gate_count"],
                "stage_statuses": {stage["stage_id"]: stage["status"] for stage in stages},
            }
        )
        if item["overall_status"] != "passed":
            open_gaps.append(
                f"Template `{template_id}` is not release-gate complete; overall_status=`{item['overall_status']}`."
            )
    if second_template_samples:
        samples = second_template_samples.get("samples", [])
        if isinstance(samples, list):
            for sample in samples:
                if not isinstance(sample, dict):
                    continue
                build_info = sample.get("frontend_build", {})
                if not isinstance(build_info, dict):
                    continue
                if build_info.get("install") != "passed" or build_info.get("build") != "passed":
                    open_gaps.append(
                        f"Second-template sample `{sample.get('run_id', '')}` does not have a green frontend build."
                    )
    nextjs_release_gate = next((item for item in release_gate_items if item["template_id"] == "nextjs-supabase"), None)
    if nextjs_release_gate is not None and nextjs_release_gate["overall_status"] != "passed":
        open_gaps.append(
            "Second template runtime smoke and release-gate baselines remain incomplete; keep promotion scoped to preview until all template-specific smoke gates are green."
        )
    return {
        "generated_at": utc_now(),
        "release_gates": release_gate_items,
        "second_template_samples": second_template_samples,
        "summary": {
            "total_templates": len(release_gate_items),
            "passed_templates": len([item for item in release_gate_items if item["overall_status"] == "passed"]),
            "planned_templates": len([item for item in release_gate_items if item["overall_status"] == "planned"]),
            "templates": templates,
            "open_gap_count": len(open_gaps),
        },
        "open_gaps": open_gaps,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# M002 P05 Release Gate Report",
        "",
        f"- Generated At: `{payload['generated_at']}`",
        f"- Total Templates: `{payload['summary']['total_templates']}`",
        f"- Passed Templates: `{payload['summary']['passed_templates']}`",
        f"- Planned Templates: `{payload['summary']['planned_templates']}`",
        "",
        "## Template Status",
        "",
    ]
    for item in payload["summary"]["templates"]:
        stage_lines = "\n".join(
            f"  - `{stage_id}`: `{status}`" for stage_id, status in item["stage_statuses"].items()
        )
        lines.extend(
            [
                f"### {item['template_id']}",
                "",
                f"- Overall Status: `{item['overall_status']}`",
                f"- Passed Gates: `{item['passed_gate_count']}` / `{item['required_gate_count']}`",
                f"- Stage Statuses:\n{stage_lines}",
                "",
            ]
        )
    sample_report = payload.get("second_template_samples", {})
    if isinstance(sample_report, dict) and sample_report.get("samples"):
        lines.extend(["## Second Template Samples", ""])
        for sample in sample_report["samples"]:
            build_info = sample.get("frontend_build", {})
            lines.extend(
                [
                    f"### {sample['keyword']}",
                    "",
                    f"- Run ID: `{sample['run_id']}`",
                    f"- Product Name: `{sample['product_name']}`",
                    f"- Output Root: `{sample['output_root']}`",
                    f"- Frontend Install: `{build_info.get('install', 'n/a')}`",
                    f"- Frontend Build: `{build_info.get('build', 'n/a')}`",
                    "",
                ]
            )
    lines.extend(["## Open Gaps", ""])
    for gap in payload["open_gaps"]:
        lines.append(f"- {gap}")
    return "\n".join(lines).rstrip() + "\n"


def run() -> int:
    payload = build_payload()
    OUTPUT_PREFIX.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PREFIX.with_suffix(".json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    OUTPUT_PREFIX.with_suffix(".md").write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
