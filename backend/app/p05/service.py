from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..localization import LocalizedText, localized_text, localized_text_list
from ..models import ArtifactRecord
from ..store import ControlPlaneStore, utc_now
from ..template_registry import (
    extract_template_id,
    get_template_definition,
    resolve_template_capability,
)
from .contracts import (
    FEATURE_MAP_SCHEMA_NAME,
    FEATURE_MAP_SCHEMA_VERSION,
    PRD_SCHEMA_NAME,
    PRD_SCHEMA_VERSION,
    FeatureSpec,
    FeatureTemplate,
    PrdDocument,
)

FEATURE_CATALOG: dict[str, tuple[FeatureTemplate, ...]] = {
    "opp_recovery_first_tracker": (
        FeatureTemplate(
            feature_id="feat_habit_management",
            name="Tracker Item Management",
            name_zh="追踪项管理",
            priority="P0",
            capability="crud",
            rationale="Users need a stable place to define and edit the primary tracked items in the workflow.",
            rationale_zh="用户需要一个稳定位置来定义和编辑流程中的核心追踪项。",
            acceptance_checks=(
                "User can create, edit, archive, and resume a tracked item.",
                "The main list shows current cadence and active state.",
            ),
            acceptance_checks_zh=(
                "用户可以创建、编辑、归档并恢复一个追踪项。",
                "主列表能显示当前频率和启用状态。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_daily_checkin",
            name="Fast Daily Logging",
            name_zh="快速每日记录",
            priority="P0",
            capability="forms",
            rationale="The core loop is a lightweight daily check-in that records progress without punitive friction.",
            rationale_zh="核心循环应该是轻量的日常打卡，在不制造惩罚摩擦的前提下记录进度。",
            acceptance_checks=(
                "User can mark a daily outcome in one interaction.",
                "Missed days do not permanently block future check-ins.",
            ),
            acceptance_checks_zh=(
                "用户可以通过一次交互标记当天结果。",
                "漏打卡不会永久阻塞后续记录。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_recovery_flow",
            name="Recovery Flow",
            name_zh="恢复流程",
            priority="P0",
            capability="lists",
            rationale="The product promise is helping users recover after lapses rather than resetting them to failure.",
            rationale_zh="产品承诺是在中断后帮助用户恢复，而不是把他们重置到失败状态。",
            acceptance_checks=(
                "User can restart a habit without deleting history.",
                "UI suggests a recovery action after a missed streak.",
            ),
            acceptance_checks_zh=(
                "用户可以在不删除历史记录的情况下重新开始一个习惯。",
                "在连续打卡中断后，界面会建议一个恢复动作。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_reflection_notes",
            name="Reflection Notes",
            name_zh="反思笔记",
            priority="P1",
            capability="notes",
            rationale="Brief reflections explain why a lapse happened and what to try next.",
            rationale_zh="简短反思能解释为什么会中断，以及下一次可以尝试什么。",
            acceptance_checks=(
                "User can attach a short note to a daily check-in.",
                "Recent reflections are visible from the habit detail page.",
            ),
            acceptance_checks_zh=(
                "用户可以给一次日常打卡附上一条简短笔记。",
                "最近的反思内容可以在习惯详情页查看。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_reminder_rules",
            name="Reminder Rules",
            name_zh="提醒规则",
            priority="P1",
            capability="reminders",
            rationale="Gentle reminders reinforce consistency without turning the tracker into a nagging streak app.",
            rationale_zh="温和提醒可以强化连续性，同时避免让产品变成令人厌烦的连续打卡应用。",
            acceptance_checks=(
                "User can configure reminder timing per habit.",
                "Reminders can be paused without deleting the habit.",
            ),
            acceptance_checks_zh=(
                "用户可以为每个习惯配置提醒时间。",
                "提醒可以暂停，而不必删除该习惯。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_ai_coach",
            name="AI Recovery Coach",
            name_zh="AI 恢复教练",
            priority="P1",
            capability="ai_assistant",
            rationale="An AI coach could personalize recovery plans, but this exceeds the fixed template boundary for M001.",
            rationale_zh="AI 教练可以提供个性化恢复方案，但这超出了 M001 的固定模板边界。",
            acceptance_checks=(
                "System generates personalized recovery guidance.",
            ),
            acceptance_checks_zh=(
                "系统会生成个性化恢复建议。",
            ),
            blocked_reason="Requires an always-on AI coaching surface outside the fixed template contract.",
            blocked_reason_zh="需要一个常驻 AI 辅导界面，超出固定模板契约。",
        ),
    ),
    "opp_ten_second_logging": (
        FeatureTemplate(
            feature_id="feat_quick_capture",
            name="Quick Capture",
            name_zh="快速录入",
            priority="P0",
            capability="forms",
            rationale="The product wins if users can log progress in under ten seconds.",
            rationale_zh="如果用户能在十秒内完成一次记录，这个产品就具备明显优势。",
            acceptance_checks=(
                "User can log progress from the first screen in one interaction.",
                "No setup wizard is required before the first check-in.",
            ),
            acceptance_checks_zh=(
                "用户可以在首屏通过一次交互完成记录。",
                "首次打卡前不需要设置向导。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_habit_templates",
            name="Habit Templates",
            name_zh="模板列表",
            priority="P0",
            capability="lists",
            rationale="Templates reduce setup time and keep onboarding friction low.",
            rationale_zh="模板能减少设置时间，并把 onboarding 摩擦保持在较低水平。",
            acceptance_checks=(
                "User can start from a small set of starter templates.",
                "Template selection pre-fills a new habit with sensible defaults.",
            ),
            acceptance_checks_zh=(
                "用户可以从一小组起始模板开始。",
                "选择模板后，新建习惯会自动填入合理默认值。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_basic_stats",
            name="Basic Progress Stats",
            name_zh="基础统计",
            priority="P1",
            capability="basic_stats",
            rationale="Users still need a lightweight sense of progress after fast daily logging.",
            rationale_zh="即使完成了快速记录，用户仍然需要一个轻量的进展反馈。",
            acceptance_checks=(
                "User can see completion counts and recent streak trends.",
            ),
            acceptance_checks_zh=(
                "用户可以看到完成次数和近期连续记录趋势。",
            ),
        ),
    ),
    "opp_minimalist_tracker": (
        FeatureTemplate(
            feature_id="feat_minimal_dashboard",
            name="Minimal Dashboard",
            name_zh="极简仪表盘",
            priority="P0",
            capability="lists",
            rationale="The main differentiation is a low-noise surface with only the core daily actions.",
            rationale_zh="主要差异点是一个低噪音界面，只保留核心的日常动作。",
            acceptance_checks=(
                "Dashboard shows only active habits and current status.",
            ),
            acceptance_checks_zh=(
                "仪表盘只展示活跃习惯和当前状态。",
            ),
        ),
        FeatureTemplate(
            feature_id="feat_distraction_free_mode",
            name="Distraction-Free Mode",
            name_zh="免打扰模式",
            priority="P1",
            capability="filters",
            rationale="Users want to suppress noise and focus on the next useful action.",
            rationale_zh="用户希望压低噪音，把注意力放在下一个真正有用的动作上。",
            acceptance_checks=(
                "User can switch to a compact mode that hides secondary stats and chrome.",
            ),
            acceptance_checks_zh=(
                "用户可以切换到隐藏次级统计和装饰元素的紧凑模式。",
            ),
        ),
    ),
}


class ScopePlanningService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def generate_scope(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        template_definition = self._resolve_template_definition(run)
        selection_payload, source_artifact = self._load_selected_opportunity(run_id)
        selected_opportunity = selection_payload["selected_opportunity"]
        feature_specs = self._build_feature_specs(selected_opportunity, template_definition.template_id)
        included = [feature for feature in feature_specs if feature.supported_by_template]
        blocked = [feature for feature in feature_specs if not feature.supported_by_template]
        feature_map_payload = self._build_feature_map_payload(
            run_id=run_id,
            source_artifact=source_artifact,
            template_definition=template_definition,
            selected_opportunity=selected_opportunity,
            included_features=included,
            blocked_features=blocked,
            excluded_feature_ids=[],
            scope_status="awaiting_confirmation",
        )
        prd_payload = self._build_prd_payload(
            run_id=run_id,
            source_artifact=source_artifact,
            run=run,
            template_definition=template_definition,
            selected_opportunity=selected_opportunity,
            included_features=included,
            blocked_features=blocked,
            excluded_feature_ids=[],
            scope_status="awaiting_confirmation",
        )

        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P05",
            message="P05 scope generation started.",
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P05",
            status="running",
            detail={
                "mode": "deterministic-scope",
                "template_id": template_definition.template_id,
                "selected_opportunity_id": selected_opportunity["opportunity_id"],
                "included_feature_ids": [feature.feature_id for feature in included],
                "blocked_feature_ids": [feature.feature_id for feature in blocked],
                "supported_feature_count": len(included),
                "blocked_feature_count": len(blocked),
                "awaiting_scope_confirmation": True,
            },
        )
        self._save_scope_artifacts(run_id, feature_map_payload, prd_payload)
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P05",
            message="P05 scope generated and waiting for confirmation.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def confirm_scope(
        self,
        run_id: str,
        excluded_feature_ids: list[str] | None = None,
        rationale: str | None = None,
    ) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        template_definition = self._resolve_template_definition(run)
        selection_payload, source_artifact = self._load_selected_opportunity(run_id)
        selected_opportunity = selection_payload["selected_opportunity"]
        feature_specs = self._build_feature_specs(selected_opportunity, template_definition.template_id)
        included = [feature for feature in feature_specs if feature.supported_by_template]
        blocked = [feature for feature in feature_specs if not feature.supported_by_template]
        excluded_feature_ids = excluded_feature_ids or []

        allowed_exclusions = {feature.feature_id for feature in included}
        unknown_exclusions = [feature_id for feature_id in excluded_feature_ids if feature_id not in allowed_exclusions]
        if unknown_exclusions:
            raise ValueError(f"unknown or unsupported excluded_feature_ids: {', '.join(unknown_exclusions)}")

        confirmed_included = [feature for feature in included if feature.feature_id not in excluded_feature_ids]
        if not confirmed_included:
            raise ValueError("at least one supported feature must remain in scope")

        feature_map_payload = self._build_feature_map_payload(
            run_id=run_id,
            source_artifact=source_artifact,
            template_definition=template_definition,
            selected_opportunity=selected_opportunity,
            included_features=confirmed_included,
            blocked_features=blocked,
            excluded_feature_ids=excluded_feature_ids,
            scope_status="confirmed",
        )
        prd_payload = self._build_prd_payload(
            run_id=run_id,
            source_artifact=source_artifact,
            run=run,
            template_definition=template_definition,
            selected_opportunity=selected_opportunity,
            included_features=confirmed_included,
            blocked_features=blocked,
            excluded_feature_ids=excluded_feature_ids,
            scope_status="confirmed",
        )
        decision_rationale = rationale or (
            "Scope confirmed after removing unsupported or intentionally deferred features."
        )

        self.store.add_decision(
            run_id=run_id,
            phase_name="P05",
            decision_key="excluded-feature-ids",
            decision_value=",".join(excluded_feature_ids),
            rationale=decision_rationale,
        )
        self._save_scope_artifacts(run_id, feature_map_payload, prd_payload)
        self.store.set_phase_status(
            run_id,
            phase_name="P05",
            status="completed",
            detail={
                "mode": "deterministic-scope",
                "template_id": template_definition.template_id,
                "selected_opportunity_id": selected_opportunity["opportunity_id"],
                "included_feature_ids": [feature.feature_id for feature in confirmed_included],
                "blocked_feature_ids": [feature.feature_id for feature in blocked],
                "excluded_feature_ids": excluded_feature_ids,
                "supported_feature_count": len(confirmed_included),
                "blocked_feature_count": len(blocked),
                "awaiting_scope_confirmation": False,
                "artifacts": ["feature-map", "prd"],
            },
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P05",
            message="P05 scope confirmed.",
        )
        self.store.mark_template_reconciliation_completed(
            run_id,
            completed_phase="P05",
            completed_by="p05.confirm_scope",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def _load_selected_opportunity(self, run_id: str) -> tuple[dict[str, Any], ArtifactRecord]:
        detail = self.store.get_run_detail(run_id)
        artifacts = [
            artifact
            for artifact in detail.artifacts
            if artifact.phase_name == "P04"
            and artifact.artifact_name == "selected-opportunity"
            and artifact.format == "json"
        ]
        if not artifacts:
            raise RuntimeError("P05 requires selected-opportunity.json from P04")
        artifact = artifacts[-1]
        payload = json.loads((self.store.root / artifact.path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("selected-opportunity artifact must be a JSON object")
        return payload, artifact

    def _build_feature_specs(self, selected_opportunity: dict[str, Any], template_id: str) -> list[FeatureSpec]:
        opportunity_id = str(selected_opportunity["opportunity_id"])
        templates = FEATURE_CATALOG.get(opportunity_id)
        if not templates:
            raise RuntimeError(f"no feature catalog found for opportunity {opportunity_id}")
        evidence_ids = list(selected_opportunity.get("evidence_ids", []))

        features: list[FeatureSpec] = []
        for template in templates:
            capability_resolution = resolve_template_capability(template_id, template.capability)
            supported = capability_resolution.supported and template.blocked_reason is None
            blocked_reason = None
            blocked_reason_localized = None
            if not supported:
                blocked_reason = template.blocked_reason or capability_resolution.reason
                blocked_reason_localized = (
                    localized_text(
                        template.blocked_reason,
                        template.blocked_reason_zh or template.blocked_reason,
                    )
                    if template.blocked_reason is not None
                    else capability_resolution.reason_localized
                )
            features.append(
                FeatureSpec(
                    feature_id=template.feature_id,
                    name=template.name,
                    name_localized=localized_text(template.name, template.name_zh),
                    priority=template.priority,
                    capability=template.capability,
                    supported_by_template=supported,
                    evidence_ids=evidence_ids,
                    acceptance_checks=list(template.acceptance_checks),
                    acceptance_checks_localized=localized_text_list(
                        template.acceptance_checks,
                        template.acceptance_checks_zh,
                    ),
                    rationale=template.rationale,
                    rationale_localized=localized_text(template.rationale, template.rationale_zh),
                    blocked_reason=blocked_reason,
                    blocked_reason_localized=blocked_reason_localized,
                    status="proposed" if supported else "blocked",
                )
            )
        return features

    def _build_feature_map_payload(
        self,
        run_id: str,
        source_artifact: ArtifactRecord,
        template_definition: Any,
        selected_opportunity: dict[str, Any],
        included_features: list[FeatureSpec],
        blocked_features: list[FeatureSpec],
        excluded_feature_ids: list[str],
        scope_status: str,
    ) -> dict[str, Any]:
        included_features = [
            replace(feature, status="included") for feature in included_features
        ]
        blocked_features = [
            replace(feature, status="blocked") for feature in blocked_features
        ]
        guardrails = list(template_definition.template_guardrails) + [
            f"Only features compatible with template `{template_definition.template_id}` may advance.",
            "Unsupported features must remain blocked or be manually removed before P06.",
        ]
        guardrails_zh = [
            item.zh for item in template_definition.template_guardrails_localized
        ] + [
            f"只有兼容模板 `{template_definition.template_id}` 的功能才能继续推进。",
            "不兼容功能必须保持 blocked，或在进入 P06 前人工移除。",
        ]
        return {
            "schema": FEATURE_MAP_SCHEMA_NAME,
            "schema_version": FEATURE_MAP_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "scope_status": scope_status,
            "source_artifact": {
                "phase": source_artifact.phase_name,
                "artifact_name": source_artifact.artifact_name,
                "path": source_artifact.path,
            },
            "template": self._template_summary_payload(template_definition),
            "selected_opportunity_id": selected_opportunity["opportunity_id"],
            "excluded_feature_ids": excluded_feature_ids,
            "compatibility_summary": {
                "supported_count": len(included_features),
                "blocked_count": len(blocked_features),
            },
            "features": [feature.to_dict() for feature in included_features + blocked_features],
            "top_feature_ids": [feature.feature_id for feature in included_features if feature.priority == "P0"],
            "template_guardrails": guardrails,
            "template_guardrails_localized": [item.to_dict() for item in localized_text_list(guardrails, guardrails_zh)],
        }

    def _build_prd_payload(
        self,
        run_id: str,
        source_artifact: ArtifactRecord,
        run: Any,
        template_definition: Any,
        selected_opportunity: dict[str, Any],
        included_features: list[FeatureSpec],
        blocked_features: list[FeatureSpec],
        excluded_feature_ids: list[str],
        scope_status: str,
    ) -> dict[str, Any]:
        product_name_copy = self._localized_from_payload(selected_opportunity, "title")
        product_thesis_copy = self._localized_from_payload(selected_opportunity, "hypothesis")
        problem_statement_copy = self._localized_from_payload(selected_opportunity, "rationale")
        target_user_copy = self._target_user(run)
        goals_en, goals_zh = self._goal_set(selected_opportunity)
        non_goals_en, non_goals_zh = self._non_goals()
        prd = PrdDocument(
            run_id=run_id,
            selected_opportunity_id=selected_opportunity["opportunity_id"],
            product_name=selected_opportunity["title"],
            product_name_localized=product_name_copy,
            product_thesis=selected_opportunity["hypothesis"],
            product_thesis_localized=product_thesis_copy,
            target_user=target_user_copy.en,
            target_user_localized=target_user_copy,
            problem_statement=selected_opportunity["rationale"],
            problem_statement_localized=problem_statement_copy,
            goals=goals_en,
            goals_localized=localized_text_list(goals_en, goals_zh),
            non_goals=non_goals_en,
            non_goals_localized=localized_text_list(non_goals_en, non_goals_zh),
            p0_feature_ids=[feature.feature_id for feature in included_features if feature.priority == "P0"],
            p1_feature_ids=[feature.feature_id for feature in included_features if feature.priority == "P1"],
            blocked_feature_ids=[feature.feature_id for feature in blocked_features],
        )
        return {
            "schema": PRD_SCHEMA_NAME,
            "schema_version": PRD_SCHEMA_VERSION,
            "generated_at": utc_now(),
            "scope_status": scope_status,
            "source_artifact": {
                "phase": source_artifact.phase_name,
                "artifact_name": source_artifact.artifact_name,
                "path": source_artifact.path,
            },
            "template": self._template_summary_payload(template_definition),
            "selected_opportunity": selected_opportunity,
            "document": prd.to_dict(),
            "features": [feature.to_dict() for feature in included_features],
            "blocked_features": [feature.to_dict() for feature in blocked_features],
            "excluded_feature_ids": excluded_feature_ids,
        }

    def _resolve_template_definition(self, run: Any) -> Any:
        template_id = extract_template_id(getattr(run, "constraints", {}))
        template_definition = get_template_definition(template_id)
        if template_definition is None:
            raise RuntimeError(f"template not registered: {template_id}")
        return template_definition

    def _template_summary_payload(self, template_definition: Any) -> dict[str, Any]:
        return {
            "template_id": template_definition.template_id,
            "name": template_definition.name,
            "name_localized": template_definition.name_localized.to_dict(),
            "lifecycle": template_definition.lifecycle,
            "generation_status": template_definition.generation_status,
            "frontend_stack": template_definition.frontend_stack,
            "backend_stack": template_definition.backend_stack,
            "datastore": template_definition.datastore,
            "capability_summary": template_definition.capability_summary(),
        }

    def _target_user(self, run: Any) -> LocalizedText:
        keyword = " ".join(str(run.keyword).strip().split()) or "tracker"
        keyword_lower = keyword.lower()
        return localized_text(
            f"People looking for a constrained, low-friction {keyword_lower} experience inside the fixed web template.",
            f"希望在固定 Web 模板内获得克制、低摩擦{self._zh_product_label(keyword)}产品体验的人群。",
        )

    def _goal_set(self, selected_opportunity: dict[str, Any]) -> tuple[list[str], list[str]]:
        opportunity_id = str(selected_opportunity["opportunity_id"])
        specific = {
            "opp_recovery_first_tracker": "Help users regain momentum after disruptions instead of treating lapses as failure.",
            "opp_ten_second_logging": "Reduce setup and daily logging friction so the core action can happen in seconds.",
            "opp_minimalist_tracker": "Remove clutter and secondary chrome so the next useful action stays obvious.",
        }.get(
            opportunity_id,
            "Deliver the selected opportunity without expanding beyond the constrained template contract.",
        )
        specific_zh = {
            "opp_recovery_first_tracker": "帮助用户在中断后重新找回节奏，而不是把中断视为失败。",
            "opp_ten_second_logging": "降低设置和日常记录摩擦，让核心动作可以在数秒内完成。",
            "opp_minimalist_tracker": "去掉界面杂音和次级装饰，让下一个有用动作始终保持明显。",
        }.get(
            opportunity_id,
            "在不突破受限模板契约的前提下，交付被选中的机会方向。",
        )
        return (
            [
                specific,
                "Keep the primary interaction inside the fixed React + FastAPI + SQLite template boundary.",
                "Preserve evidence traceability from features back to complaint evidence IDs.",
            ],
            [
                specific_zh,
                "将主要交互保持在固定的 React + FastAPI + SQLite 模板边界内。",
                "保留从功能项回溯到 complaint evidence ID 的证据链。",
            ],
        )

    def _non_goals(self) -> tuple[list[str], list[str]]:
        return (
            [
                "Real-time collaboration or multiplayer accountability loops.",
                "Always-on AI coaching or conversational assistant surfaces.",
                "Native mobile-only integrations outside the fixed web template.",
            ],
            [
                "实时协作或多人监督闭环。",
                "常驻式 AI 教练或对话助手界面。",
                "固定 Web 模板之外的纯原生移动端集成。",
            ],
        )

    def _save_scope_artifacts(self, run_id: str, feature_map_payload: dict[str, Any], prd_payload: dict[str, Any]) -> None:
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P05",
            artifact_name="feature-map",
            format_name="json",
            content=feature_map_payload,
            schema_name=FEATURE_MAP_SCHEMA_NAME,
            schema_version=FEATURE_MAP_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P05",
            artifact_name="feature-map",
            format_name="md",
            content=self._render_feature_map_markdown(feature_map_payload),
            schema_name=FEATURE_MAP_SCHEMA_NAME,
            schema_version=FEATURE_MAP_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P05",
            artifact_name="prd",
            format_name="json",
            content=prd_payload,
            schema_name=PRD_SCHEMA_NAME,
            schema_version=PRD_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P05",
            artifact_name="prd",
            format_name="md",
            content=self._render_prd_markdown(prd_payload),
            schema_name=PRD_SCHEMA_NAME,
            schema_version=PRD_SCHEMA_VERSION,
        )

    def _render_feature_map_markdown(self, payload: dict[str, Any]) -> str:
        lines = []
        for feature in payload["features"]:
            blocked_note = f" blocked={feature['blocked_reason']}" if feature["blocked_reason"] else ""
            blocked_note_zh = (
                f" blocked={feature['blocked_reason_localized']['zh']}"
                if feature.get("blocked_reason_localized")
                else ""
            )
            lines.append(
                f"- `{feature['feature_id']}` `{feature['priority']}` `{feature['status']}`"
                f" capability=`{feature['capability']}`{blocked_note}\n"
                f"  EN: {feature['name_localized']['en']}: {feature['rationale_localized']['en']}\n"
                f"  ZH: {feature['name_localized']['zh']}：{feature['rationale_localized']['zh']}{blocked_note_zh}\n"
                f"  Evidence IDs: {', '.join(feature['evidence_ids'])}"
            )
        features_md = "\n".join(lines)
        guardrails_md = "\n".join(
            f"- EN: {item['en']}\n"
            f"  ZH: {item['zh']}"
            for item in payload["template_guardrails_localized"]
        )
        return f"""# Feature Map / 功能范围图

- Run ID: `{payload["run_id"]}`
- Generated At: `{payload["generated_at"]}`
- Scope Status: `{payload["scope_status"]}`
- Selected Opportunity: `{payload["selected_opportunity_id"]}`
- Excluded Feature IDs: {', '.join(payload["excluded_feature_ids"]) or 'none'}

## Features / 功能项

{features_md}

## Guardrails / 模板护栏

{guardrails_md}
"""

    def _render_prd_markdown(self, payload: dict[str, Any]) -> str:
        document = payload["document"]
        goals = "\n".join(
            f"- EN: {item['en']}\n"
            f"  ZH: {item['zh']}"
            for item in document["goals_localized"]
        )
        non_goals = "\n".join(
            f"- EN: {item['en']}\n"
            f"  ZH: {item['zh']}"
            for item in document["non_goals_localized"]
        )
        p0 = ", ".join(document["p0_feature_ids"]) or "none"
        p1 = ", ".join(document["p1_feature_ids"]) or "none"
        blocked = ", ".join(document["blocked_feature_ids"]) or "none"
        return f"""# PRD / 产品需求文档

- Run ID: `{document["run_id"]}`
- Product: `{document["product_name"]}` / `{document["product_name_localized"]["zh"]}`
- Opportunity: `{document["selected_opportunity_id"]}`
- Scope Status: `{payload["scope_status"]}`

## Thesis / 产品论点

EN: {document["product_thesis_localized"]["en"]}

ZH: {document["product_thesis_localized"]["zh"]}

## Problem / 问题定义

EN: {document["problem_statement_localized"]["en"]}

ZH: {document["problem_statement_localized"]["zh"]}

## Target User / 目标用户

EN: {document["target_user_localized"]["en"]}

ZH: {document["target_user_localized"]["zh"]}

## Goals / 目标

{goals}

## Non-Goals / 非目标

{non_goals}

## Scope / 范围

- P0 Features: {p0}
- P1 Features: {p1}
- Blocked Features: {blocked}
"""

    def _localized_from_payload(self, payload: dict[str, Any], field: str) -> LocalizedText:
        localized = payload.get(f"{field}_localized")
        if isinstance(localized, dict):
            return localized_text(
                str(localized.get("en", payload.get(field, ""))),
                str(localized.get("zh", payload.get(field, ""))),
            )
        fallback = str(payload.get(field, ""))
        return localized_text(fallback, fallback)

    def _zh_product_label(self, keyword: str) -> str:
        lowered = keyword.lower()
        if "goal" in lowered:
            return "目标追踪器"
        if "routine" in lowered:
            return "日常追踪器"
        if "habit" in lowered:
            return "习惯追踪器"
        return "追踪器"


def build_p05_service(project_root: Path, store: ControlPlaneStore) -> ScopePlanningService:
    return ScopePlanningService(project_root=project_root, store=store)
