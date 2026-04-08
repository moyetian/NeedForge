from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .localization import LocalizedText, localized_text

TEMPLATE_SMOKE_GATE_SCHEMA_NAME = "template-smoke-gate"
TEMPLATE_SMOKE_GATE_SCHEMA_VERSION = "1.0.0"


@dataclass(slots=True)
class TemplateSmokeGateStage:
    stage_id: str
    stage_name: str
    stage_name_localized: LocalizedText
    gate_type: str
    status: str
    required: bool
    baseline_name: str
    report_path: str
    expected_key: str
    expected_value: str
    notes: tuple[str, ...] = ()
    notes_localized: tuple[LocalizedText, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TemplateSmokeGatePlan:
    template_id: str
    plan_id: str
    status: str
    stages: tuple[TemplateSmokeGateStage, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_TEMPLATE_SMOKE_GATES: dict[str, TemplateSmokeGatePlan] = {
    "react-fastapi-sqlite": TemplateSmokeGatePlan(
        template_id="react-fastapi-sqlite",
        plan_id="react-fastapi-sqlite@1.0.0",
        status="available",
        stages=(
            TemplateSmokeGateStage(
                stage_id="p02-live-smoke",
                stage_name="P02 Live Smoke",
                stage_name_localized=localized_text("P02 Live Smoke", "P02 实时采集验证"),
                gate_type="p02_live_plan",
                status="available",
                required=True,
                baseline_name="stable-community-baseline",
                report_path="research/p02-live-smoke-stable-community-baseline.json",
                expected_key="plan_name",
                expected_value="stable-community-baseline",
                notes=(
                    "Uses the current stable community-backed baseline for live complaint ingestion.",
                ),
                notes_localized=(
                    localized_text(
                        "Uses the current stable community-backed baseline for live complaint ingestion.",
                        "使用当前稳定的社区源 baseline 作为实时 complaint ingestion gate。",
                    ),
                ),
            ),
            TemplateSmokeGateStage(
                stage_id="p07-runtime-smoke",
                stage_name="P07 Runtime Smoke",
                stage_name_localized=localized_text("P07 Runtime Smoke", "P07 运行验证"),
                gate_type="runtime_smoke_regression_set",
                status="available",
                required=True,
                baseline_name="sample-keywords",
                report_path="research/p07-runtime-smoke-batch.json",
                expected_key="selection.regression_set",
                expected_value="sample-keywords",
                notes=(
                    "Reuses the representative generated-app runtime smoke regression set.",
                ),
                notes_localized=(
                    localized_text(
                        "Reuses the representative generated-app runtime smoke regression set.",
                        "复用当前代表性的 generated-app runtime smoke regression set。",
                    ),
                ),
            ),
        ),
    ),
    "nextjs-supabase": TemplateSmokeGatePlan(
        template_id="nextjs-supabase",
        plan_id="nextjs-supabase@0.1.0-preview",
        status="available",
        stages=(
            TemplateSmokeGateStage(
                stage_id="p02-live-smoke",
                stage_name="P02 Live Smoke",
                stage_name_localized=localized_text("P02 Live Smoke", "P02 实时采集验证"),
                gate_type="p02_live_plan",
                status="available",
                required=True,
                baseline_name="stable-community-baseline",
                report_path="research/p02-live-smoke-stable-community-baseline.json",
                expected_key="plan_name",
                expected_value="stable-community-baseline",
                notes=(
                    "Reuses the stable community-backed live smoke baseline because P02 evidence ingestion is template-agnostic.",
                ),
                notes_localized=(
                    localized_text(
                        "Reuses the stable community-backed live smoke baseline because P02 evidence ingestion is template-agnostic.",
                        "由于 P02 证据采集本身与模板无关，这里复用稳定的社区源 live smoke baseline。",
                    ),
                ),
            ),
            TemplateSmokeGateStage(
                stage_id="p07-runtime-smoke",
                stage_name="P07 Runtime Smoke",
                stage_name_localized=localized_text("P07 Runtime Smoke", "P07 运行验证"),
                gate_type="runtime_smoke_regression_set",
                status="available",
                required=True,
                baseline_name="nextjs-supabase-preview",
                report_path="research/p07-runtime-smoke-nextjs-supabase-preview.json",
                expected_key="selection.regression_set",
                expected_value="nextjs-supabase-preview",
                notes=(
                    "Runs template-specific preview smoke against the generated Next.js + Supabase sample set.",
                ),
                notes_localized=(
                    localized_text(
                        "Runs template-specific preview smoke against the generated Next.js + Supabase sample set.",
                        "针对生成出的 Next.js + Supabase 样例集合执行模板级预览运行验证。",
                    ),
                ),
            ),
        ),
    ),
}


def list_template_smoke_gate_plans() -> list[TemplateSmokeGatePlan]:
    return list(_TEMPLATE_SMOKE_GATES.values())


def get_template_smoke_gate_plan(template_id: str) -> TemplateSmokeGatePlan | None:
    return _TEMPLATE_SMOKE_GATES.get(template_id)
