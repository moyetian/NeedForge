from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..localization import localized_text, localized_text_list
from ..models import ArtifactRecord
from ..store import ControlPlaneStore, utc_now
from .contracts import (
    OPPORTUNITY_REPORT_SCHEMA_NAME,
    OPPORTUNITY_REPORT_SCHEMA_VERSION,
    SCORING_RUBRIC_VERSION,
    SELECTED_OPPORTUNITY_SCHEMA_NAME,
    SELECTED_OPPORTUNITY_SCHEMA_VERSION,
    OpportunityItem,
    OpportunityScorecard,
    OpportunityTemplate,
)

OPPORTUNITY_TEMPLATES: dict[str, OpportunityTemplate] = {
    "cluster_recovery_friction": OpportunityTemplate(
        cluster_id="cluster_recovery_friction",
        opportunity_id="opp_recovery_first_tracker",
        title="Recovery-First {product_label}",
        title_zh="恢复优先型{product_label_zh}",
        hypothesis="A {product_label_lower} that optimizes for missed-day recovery, softer streaks, and guilt-free restarts.",
        hypothesis_zh="一个为“中断后恢复”而设计的{product_label_zh}，提供更柔和的连续性和无负担的重新开始。",
        rationale_template="Targets users who abandon current tools when the product punishes lapses instead of guiding recovery.",
        rationale_template_zh="面向那些会因为产品惩罚中断、而非帮助恢复节奏而放弃现有工具的用户。",
        template_fit_score=5,
        implementation_risk_score=1,
        risk_reasons=("Needs careful UX language, but stays within CRUD/reminder patterns.",),
        risk_reasons_zh=("需要谨慎处理 UX 文案，但仍处于 CRUD/提醒类模式边界内。",),
    ),
    "cluster_fast_capture_friction": OpportunityTemplate(
        cluster_id="cluster_fast_capture_friction",
        opportunity_id="opp_ten_second_logging",
        title="Ten-Second {product_label}",
        title_zh="十秒记录型{product_label_zh}",
        hypothesis="A {product_label_lower} centered on near-zero setup and one-tap daily logging across web and mobile browsers.",
        hypothesis_zh="一个以近零设置成本和单次点击日常记录为核心的{product_label_zh}，适合网页和移动浏览器。",
        rationale_template="Targets users who bounce when configuration and daily logging take too many taps or too much time.",
        rationale_template_zh="面向那些会在配置和日常记录步骤过多、耗时过长时流失的用户。",
        template_fit_score=5,
        implementation_risk_score=1,
        risk_reasons=("Requires UX discipline, but the functional scope is still template-friendly.",),
        risk_reasons_zh=("需要严格控制 UX，但功能范围仍适合模板化落地。",),
    ),
    "cluster_low_noise_simplicity": OpportunityTemplate(
        cluster_id="cluster_low_noise_simplicity",
        opportunity_id="opp_minimalist_tracker",
        title="Minimalist {product_label}",
        title_zh="极简{product_label_zh}",
        hypothesis="A lightweight {product_label_lower} with stripped-back screens, minimal chrome, and no gamified clutter.",
        hypothesis_zh="一个轻量、低噪音的{product_label_zh}，去掉多余界面、装饰和游戏化干扰。",
        rationale_template="Targets users who want a simple tracker instead of dashboards, badges, or noisy surfaces.",
        rationale_template_zh="面向更想要简单追踪器，而不是仪表盘、徽章或高噪音界面的用户。",
        template_fit_score=5,
        implementation_risk_score=2,
        risk_reasons=("Differentiation is mostly UX quality, so product positioning could blur with generic trackers.",),
        risk_reasons_zh=("差异化主要来自 UX 质量，产品定位可能与通用追踪器重叠。",),
    ),
}


class NeedsJudgeService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def judge_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        pain_payload, source_artifact = self._load_pain_points_payload(run_id)
        clusters = pain_payload.get("clusters")
        if not isinstance(clusters, list) or not clusters:
            raise RuntimeError("P04 requires a non-empty pain-points artifact from P03")

        opportunities = [self._score_cluster(cluster, run.keyword) for cluster in clusters]
        opportunities.sort(key=lambda item: item.total_score, reverse=True)
        top_ids = [item.opportunity_id for item in opportunities[:3]]
        report_payload = self._build_report_payload(run_id, source_artifact, opportunities, awaiting_selection=True)

        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P04",
            message="P04 needs judge started.",
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P04",
            status="running",
            detail={
                "mode": "deterministic-rubric",
                "source_phase": "P03",
                "opportunity_count": len(opportunities),
                "top_opportunity_ids": top_ids,
                "awaiting_selection": True,
            },
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P04",
            artifact_name="opportunity-report",
            format_name="json",
            content=report_payload,
            schema_name=OPPORTUNITY_REPORT_SCHEMA_NAME,
            schema_version=OPPORTUNITY_REPORT_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P04",
            artifact_name="opportunity-report",
            format_name="md",
            content=self._render_report_markdown(report_payload),
            schema_name=OPPORTUNITY_REPORT_SCHEMA_NAME,
            schema_version=OPPORTUNITY_REPORT_SCHEMA_VERSION,
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P04",
            message="P04 opportunity report generated and waiting for selection.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def select_opportunity(self, run_id: str, opportunity_id: str, rationale: str | None = None) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        report_payload, report_artifact = self._load_opportunity_report(run_id)
        opportunities = report_payload.get("opportunities")
        if not isinstance(opportunities, list) or not opportunities:
            raise RuntimeError("P04 requires opportunity-report.json before selection")

        match = next((item for item in opportunities if item.get("opportunity_id") == opportunity_id), None)
        if match is None:
            raise ValueError(f"unknown opportunity_id: {opportunity_id}")

        rejected_ids = [item["opportunity_id"] for item in opportunities if item.get("opportunity_id") != opportunity_id]
        rationale_copy = self._selection_rationale_copy(opportunity_id, rationale)
        selection_rationale = rationale_copy.en
        selection_payload = {
            "schema": SELECTED_OPPORTUNITY_SCHEMA_NAME,
            "schema_version": SELECTED_OPPORTUNITY_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "source_artifact": {
                "phase": report_artifact.phase_name,
                "artifact_name": report_artifact.artifact_name,
                "path": report_artifact.path,
            },
            "selected_opportunity": match,
            "rejected_opportunity_ids": rejected_ids,
            "rationale": selection_rationale,
            "rationale_localized": rationale_copy.to_dict(),
        }

        self.store.add_decision(
            run_id=run_id,
            phase_name="P04",
            decision_key="selected-opportunity-id",
            decision_value=opportunity_id,
            rationale=selection_rationale,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P04",
            artifact_name="selected-opportunity",
            format_name="json",
            content=selection_payload,
            schema_name=SELECTED_OPPORTUNITY_SCHEMA_NAME,
            schema_version=SELECTED_OPPORTUNITY_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P04",
            artifact_name="selected-opportunity",
            format_name="md",
            content=self._render_selection_markdown(selection_payload),
            schema_name=SELECTED_OPPORTUNITY_SCHEMA_NAME,
            schema_version=SELECTED_OPPORTUNITY_SCHEMA_VERSION,
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P04",
            status="completed",
            detail={
                "mode": "deterministic-rubric",
                "selected_opportunity_id": opportunity_id,
                "rejected_opportunity_ids": rejected_ids,
                "awaiting_selection": False,
                "artifacts": ["opportunity-report", "selected-opportunity"],
            },
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P04",
            message=f"P04 opportunity {opportunity_id} selected.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def _load_pain_points_payload(self, run_id: str) -> tuple[dict[str, Any], ArtifactRecord]:
        detail = self.store.get_run_detail(run_id)
        artifacts = [
            artifact
            for artifact in detail.artifacts
            if artifact.phase_name == "P03" and artifact.artifact_name == "pain-points" and artifact.format == "json"
        ]
        if not artifacts:
            raise RuntimeError("P04 requires P03 pain-points.json to exist")
        artifact = artifacts[-1]
        payload = json.loads((self.store.root / artifact.path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("pain-points artifact must be a JSON object")
        return payload, artifact

    def _load_opportunity_report(self, run_id: str) -> tuple[dict[str, Any], ArtifactRecord]:
        detail = self.store.get_run_detail(run_id)
        artifacts = [
            artifact
            for artifact in detail.artifacts
            if artifact.phase_name == "P04"
            and artifact.artifact_name == "opportunity-report"
            and artifact.format == "json"
        ]
        if not artifacts:
            raise RuntimeError("P04 requires opportunity-report.json before selection")
        artifact = artifacts[-1]
        payload = json.loads((self.store.root / artifact.path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("opportunity-report artifact must be a JSON object")
        return payload, artifact

    def _score_cluster(self, cluster: dict[str, Any], keyword: str) -> OpportunityItem:
        cluster_id = str(cluster["cluster_id"])
        context = self._keyword_context(keyword)
        template = OPPORTUNITY_TEMPLATES.get(
            cluster_id,
            OpportunityTemplate(
                cluster_id=cluster_id,
                opportunity_id=f"opp_{cluster_id}",
                title=str(cluster["title"]),
                title_zh=self._localized_field(cluster, "title").zh,
                hypothesis=str(cluster["summary"]),
                hypothesis_zh=self._localized_field(cluster, "summary").zh,
                rationale_template="This opportunity is derived directly from the underlying pain cluster.",
                rationale_template_zh="该机会直接从底层痛点聚类中提炼而来。",
                template_fit_score=3,
                implementation_risk_score=3,
                risk_reasons=("Needs more manual scope review before code generation.",),
                risk_reasons_zh=("在进入代码生成前，需要更多人工 scope 复核。",),
            ),
        )

        severity = str(cluster.get("severity", "low"))
        severity_zh = {"high": "高", "medium": "中", "low": "低"}.get(severity, severity)
        severity_score = {"high": 5, "medium": 3, "low": 2}.get(severity, 2)
        complaint_count = int(cluster.get("complaint_count", 0))
        source_count = int(cluster.get("source_count", 0))

        advocate_score = severity_score + min(5, complaint_count) + min(4, source_count)
        advocate_reasons = [
            f"{complaint_count} complaints reinforce the pain cluster.",
            f"{source_count} sources reduce single-source bias.",
            f"Cluster severity is `{severity}`.",
        ]
        advocate_reasons_zh = [
            f"{complaint_count} 条抱怨共同指向这个痛点簇。",
            f"{source_count} 个来源降低了单一来源偏差。",
            f"该簇严重度为 `{severity_zh}`。",
        ]

        skeptic_score = template.implementation_risk_score + max(0, 4 - source_count)
        skeptic_reasons = list(template.risk_reasons) + [
            f"Source coverage penalty: {max(0, 4 - source_count)}.",
        ]
        skeptic_reasons_zh = list(template.risk_reasons_zh) + [
            f"来源覆盖惩罚: {max(0, 4 - source_count)}。",
        ]

        synthesizer_score = template.template_fit_score + severity_score + max(0, source_count - 1)
        synthesizer_reasons = [
            f"Template fit score is {template.template_fit_score}/5.",
            "The opportunity stays within the fixed React + FastAPI + SQLite template boundary.",
        ]
        synthesizer_reasons_zh = [
            f"模板适配得分为 {template.template_fit_score}/5。",
            "该机会仍处于固定的 React + FastAPI + SQLite 模板边界内。",
        ]

        total_score = advocate_score * 4 + synthesizer_score * 3 - skeptic_score * 2
        recommendation = "advance" if total_score >= 40 else "review"

        return OpportunityItem(
            opportunity_id=template.opportunity_id,
            cluster_id=cluster_id,
            title=template.title.format(**context),
            title_localized=localized_text(
                template.title.format(**context),
                template.title_zh.format(**context),
            ),
            hypothesis=template.hypothesis.format(**context),
            hypothesis_localized=localized_text(
                template.hypothesis.format(**context),
                template.hypothesis_zh.format(**context),
            ),
            rationale=template.rationale_template.format(**context),
            rationale_localized=localized_text(
                template.rationale_template.format(**context),
                template.rationale_template_zh.format(**context),
            ),
            supported_by_template=template.template_fit_score >= 4,
            evidence_ids=list(cluster.get("evidence_ids", [])),
            advocate=OpportunityScorecard(
                score=advocate_score,
                reasons=advocate_reasons,
                reasons_localized=localized_text_list(advocate_reasons, advocate_reasons_zh),
            ),
            skeptic=OpportunityScorecard(
                score=skeptic_score,
                reasons=skeptic_reasons,
                reasons_localized=localized_text_list(skeptic_reasons, skeptic_reasons_zh),
            ),
            synthesizer=OpportunityScorecard(
                score=synthesizer_score,
                reasons=synthesizer_reasons,
                reasons_localized=localized_text_list(synthesizer_reasons, synthesizer_reasons_zh),
            ),
            total_score=total_score,
            recommendation=recommendation,
        )

    def _keyword_context(self, keyword: str) -> dict[str, str]:
        normalized = " ".join(keyword.strip().split()) or "tracker"
        return {
            "product_label": normalized.title(),
            "product_label_lower": normalized.lower(),
            "product_label_zh": self._zh_product_label(normalized),
        }

    def _build_report_payload(
        self,
        run_id: str,
        source_artifact: ArtifactRecord,
        opportunities: list[OpportunityItem],
        awaiting_selection: bool,
    ) -> dict[str, Any]:
        return {
            "schema": OPPORTUNITY_REPORT_SCHEMA_NAME,
            "schema_version": OPPORTUNITY_REPORT_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "rubric_version": SCORING_RUBRIC_VERSION,
            "awaiting_selection": awaiting_selection,
            "source_artifact": {
                "phase": source_artifact.phase_name,
                "artifact_name": source_artifact.artifact_name,
                "path": source_artifact.path,
            },
            "top_opportunity_ids": [item.opportunity_id for item in opportunities[:3]],
            "opportunities": [item.to_dict() for item in opportunities],
        }

    def _render_report_markdown(self, payload: dict[str, Any]) -> str:
        lines = []
        for item in payload["opportunities"]:
            advocate_reasons = "\n".join(
                f"    - EN: {reason['en']}\n"
                f"      ZH: {reason['zh']}"
                for reason in item["advocate"]["reasons_localized"]
            )
            skeptic_reasons = "\n".join(
                f"    - EN: {reason['en']}\n"
                f"      ZH: {reason['zh']}"
                for reason in item["skeptic"]["reasons_localized"]
            )
            synth_reasons = "\n".join(
                f"    - EN: {reason['en']}\n"
                f"      ZH: {reason['zh']}"
                for reason in item["synthesizer"]["reasons_localized"]
            )
            lines.append(
                f"- `{item['opportunity_id']}` score={item['total_score']} `{item['recommendation']}`\n"
                f"  EN: {item['title_localized']['en']}: {item['hypothesis_localized']['en']}\n"
                f"  ZH: {item['title_localized']['zh']}：{item['hypothesis_localized']['zh']}\n"
                f"  Advocate={item['advocate']['score']} Skeptic={item['skeptic']['score']} Synthesizer={item['synthesizer']['score']}\n"
                f"  Advocate / 支持:\n{advocate_reasons}\n"
                f"  Skeptic / 质疑:\n{skeptic_reasons}\n"
                f"  Synthesizer / 综合:\n{synth_reasons}\n"
                f"  Evidence IDs: {', '.join(item['evidence_ids'])}"
            )
        opportunities_md = "\n".join(lines)
        return f"""# Opportunity Report / 机会评估报告

- Run ID: `{payload["run_id"]}`
- Generated At: `{payload["generated_at"]}`
- Rubric Version: `{payload["rubric_version"]}`
- Awaiting Selection: `{payload["awaiting_selection"]}`

## Opportunities / 候选机会

{opportunities_md}
"""

    def _render_selection_markdown(self, payload: dict[str, Any]) -> str:
        item = payload["selected_opportunity"]
        rejected = ", ".join(payload["rejected_opportunity_ids"])
        return f"""# Selected Opportunity / 已选机会

- Run ID: `{payload["run_id"]}`
- Generated At: `{payload["generated_at"]}`
- Selected Opportunity: `{item["opportunity_id"]}`
- Cluster: `{item["cluster_id"]}`
- Rejected Opportunities: {rejected}

## Rationale / 选择理由

EN: {payload["rationale_localized"]["en"]}

ZH: {payload["rationale_localized"]["zh"]}
"""

    def _localized_field(self, payload: dict[str, Any], field: str) -> Any:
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

    def _selection_rationale_copy(self, opportunity_id: str, rationale: str | None) -> Any:
        if rationale:
            return localized_text(rationale, rationale)
        return localized_text(
            f"Selected {opportunity_id} because it ranks highest while staying within the fixed template boundary.",
            f"选择 {opportunity_id}，因为它得分最高，同时仍处于固定模板边界内。",
        )


def build_p04_service(project_root: Path, store: ControlPlaneStore) -> NeedsJudgeService:
    return NeedsJudgeService(project_root=project_root, store=store)
