from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..localization import localized_text, localized_text_list
from ..models import ArtifactRecord, EvidenceRecord
from ..store import ControlPlaneStore, utc_now
from .contracts import (
    PAIN_POINTS_SCHEMA_NAME,
    PAIN_POINTS_SCHEMA_VERSION,
    ClusterAssignment,
    ClusterRule,
    PainCluster,
)

_WORD_BOUNDARY_TEMPLATE = r"\b{token}\w*\b"

CLUSTER_RULES: tuple[ClusterRule, ...] = (
    ClusterRule(
        cluster_id="cluster_recovery_friction",
        title="Recovery-Friendly Tracking",
        title_zh="恢复友好型追踪",
        summary="Users quit when trackers punish missed days instead of helping them recover momentum.",
        summary_zh="用户在被惩罚式 streak 机制压迫时会流失，更希望产品帮助他们恢复节奏。",
        keywords=("streak", "punish", "recover", "restart", "bad week", "guilt", "missed day", "all-or-nothing"),
        signals=("missed-day recovery", "streak pressure", "guilt loop"),
        signals_zh=("中断后恢复", "连续打卡压力", "愧疚循环"),
        priority=10,
    ),
    ClusterRule(
        cluster_id="cluster_fast_capture_friction",
        title="Fast Capture and Low Setup",
        title_zh="快速记录与低设置成本",
        summary="Users want a tracker that is quick to configure and even quicker to log in daily use.",
        summary_zh="用户希望 setup 足够轻，日常记录更快，避免多步骤和重配置。",
        keywords=("setup", "configure", "quick", "ten seconds", "too many taps", "few seconds", "heavy", "log"),
        signals=("heavy onboarding", "too many taps", "slow logging"),
        signals_zh=("重设置流程", "点击过多", "记录太慢"),
        priority=9,
    ),
    ClusterRule(
        cluster_id="cluster_low_noise_simplicity",
        title="Low-Noise Simplicity",
        title_zh="低噪音极简体验",
        summary="Users bounce when trackers add clutter, dashboards, or gamification instead of a lightweight flow.",
        summary_zh="用户会在仪表盘、徽章、弹窗和过度游戏化里流失，更偏好轻量干净的界面。",
        keywords=("charts", "badges", "popups", "dashboard", "noise", "clutter", "feature-heavy", "gamification"),
        signals=("ui clutter", "too much chrome", "lightweight preference"),
        signals_zh=("界面杂乱", "界面装饰过多", "偏好轻量体验"),
        priority=8,
    ),
    ClusterRule(
        cluster_id="cluster_layout_output_friction",
        title="Output and Layout Friction",
        title_zh="输出与排版摩擦",
        summary="Users notice friction when printable or visual tracker formats break layout or presentation.",
        summary_zh="当打印版式或视觉布局不稳定时，用户会明确感知到输出层面的摩擦。",
        keywords=("line up", "layout", "print", "printed-page", "overruns", "calendar"),
        signals=("layout mismatch", "print friction"),
        signals_zh=("版式不匹配", "打印摩擦"),
        priority=7,
    ),
    ClusterRule(
        cluster_id="cluster_general_product_friction",
        title="General Product Friction",
        title_zh="一般性产品摩擦",
        summary="Users encounter product friction that does not cleanly fit a narrower cluster yet.",
        summary_zh="当前证据中存在产品摩擦，但还不足以落到更窄的确定性簇。",
        keywords=(),
        signals=("general friction",),
        signals_zh=("一般性摩擦",),
        priority=0,
    ),
)


class PainClusteringService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def cluster_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        complaint_payload, source_artifact = self._load_complaints_payload(run_id)
        complaints = complaint_payload.get("items")
        if not isinstance(complaints, list) or not complaints:
            raise RuntimeError("P03 requires a non-empty complaint-records artifact from P02")

        unique_complaints = self._dedupe_complaints(complaints)
        assignments = [self._assign_cluster(item) for item in unique_complaints]
        clusters = self._build_clusters(run_id=run_id, complaints=unique_complaints, assignments=assignments)
        pain_points_payload = self._build_pain_points_payload(
            run_id=run_id,
            source_artifact=source_artifact,
            source_payload=complaint_payload,
            unique_complaints=unique_complaints,
            clusters=clusters,
        )

        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P03",
            message="P03 deterministic clustering started.",
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P03",
            status="running",
            detail={
                "mode": "deterministic",
                "source_phase": "P02",
                "source_artifact": source_artifact.artifact_name,
                "input_records": len(complaints),
                "unique_records": len(unique_complaints),
            },
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P03",
            artifact_name="pain-points",
            format_name="json",
            content=pain_points_payload,
            schema_name=PAIN_POINTS_SCHEMA_NAME,
            schema_version=PAIN_POINTS_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P03",
            artifact_name="pain-points",
            format_name="md",
            content=self._render_markdown(pain_points_payload),
            schema_name=PAIN_POINTS_SCHEMA_NAME,
            schema_version=PAIN_POINTS_SCHEMA_VERSION,
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P03",
            status="completed",
            detail={
                "mode": "deterministic",
                "source_phase": "P02",
                "cluster_count": len(clusters),
                "artifacts": ["pain-points"],
            },
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P03",
            message="P03 deterministic clustering completed.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def _load_complaints_payload(self, run_id: str) -> tuple[dict[str, Any], ArtifactRecord]:
        detail = self.store.get_run_detail(run_id)
        candidates = [
            artifact
            for artifact in detail.artifacts
            if artifact.phase_name == "P02"
            and artifact.artifact_name == "complaint-records"
            and artifact.format == "json"
        ]
        if not candidates:
            raise RuntimeError("P03 requires P02 complaint-records.json to exist")
        artifact = candidates[-1]
        path = self.store.root / artifact.path
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError("complaint-records artifact must be a JSON object")
        return payload, artifact

    def _dedupe_complaints(self, complaints: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        unique_items: list[dict[str, Any]] = []
        for item in complaints:
            normalized_text = str(item.get("normalized_text", "")).strip()
            if not normalized_text or normalized_text in seen:
                continue
            seen.add(normalized_text)
            unique_items.append(item)
        return unique_items

    def _assign_cluster(self, complaint: dict[str, Any]) -> ClusterAssignment:
        text = self._normalize(f"{complaint.get('title', '')} {complaint.get('body', '')}")
        best_rule = CLUSTER_RULES[-1]
        best_score = -1
        best_keywords: list[str] = []
        for rule in CLUSTER_RULES[:-1]:
            matched = [keyword for keyword in rule.keywords if self._keyword_present(text, keyword)]
            score = len(matched) * 10 + rule.priority
            if score > best_score:
                best_rule = rule
                best_score = score
                best_keywords = matched

        if best_score <= 0:
            best_rule = CLUSTER_RULES[-1]
            best_keywords = []

        return ClusterAssignment(
            complaint_id=str(complaint["id"]),
            cluster_id=best_rule.cluster_id,
            matched_keywords=best_keywords,
        )

    def _build_clusters(
        self,
        run_id: str,
        complaints: list[dict[str, Any]],
        assignments: list[ClusterAssignment],
    ) -> list[PainCluster]:
        complaint_lookup = {str(item["id"]): item for item in complaints}
        assignment_lookup = {assignment.complaint_id: assignment for assignment in assignments}
        existing_evidence = self._existing_evidence_map(run_id)

        clusters: list[PainCluster] = []
        for rule in CLUSTER_RULES:
            matched_complaints = [
                complaint_lookup[assignment.complaint_id]
                for assignment in assignments
                if assignment.cluster_id == rule.cluster_id
            ]
            if not matched_complaints:
                continue

            evidence_ids: list[str] = []
            representative_quotes: list[str] = []
            sources = sorted({str(item["source"]) for item in matched_complaints})
            for complaint in matched_complaints:
                assignment = assignment_lookup[str(complaint["id"])]
                evidence = self._ensure_evidence(
                    run_id=run_id,
                    complaint=complaint,
                    cluster_id=rule.cluster_id,
                    matched_keywords=assignment.matched_keywords,
                    existing_evidence=existing_evidence,
                )
                evidence_ids.append(evidence.id)
                quote = self._representative_quote(complaint)
                if quote not in representative_quotes:
                    representative_quotes.append(quote)

            severity = self._severity(len(matched_complaints), len(sources))
            clusters.append(
                PainCluster(
                    cluster_id=rule.cluster_id,
                    title=rule.title,
                    title_localized=localized_text(rule.title, rule.title_zh),
                    summary=rule.summary,
                    summary_localized=localized_text(rule.summary, rule.summary_zh),
                    severity=severity,
                    source_count=len(sources),
                    complaint_count=len(matched_complaints),
                    evidence_ids=evidence_ids,
                    complaint_ids=[str(item["id"]) for item in matched_complaints],
                    representative_quotes=representative_quotes[:3],
                    signals=list(rule.signals),
                    signals_localized=localized_text_list(rule.signals, rule.signals_zh),
                    sources=sources,
                )
            )

        clusters.sort(key=lambda cluster: (self._severity_rank(cluster.severity), cluster.complaint_count, cluster.source_count), reverse=True)
        return clusters

    def _existing_evidence_map(self, run_id: str) -> dict[tuple[str, str, str], EvidenceRecord]:
        detail = self.store.get_run_detail(run_id)
        mapping: dict[tuple[str, str, str], EvidenceRecord] = {}
        for evidence in detail.evidences:
            mapping[(evidence.complaint_id, evidence.cluster_id, evidence.source)] = evidence
        return mapping

    def _ensure_evidence(
        self,
        run_id: str,
        complaint: dict[str, Any],
        cluster_id: str,
        matched_keywords: list[str],
        existing_evidence: dict[tuple[str, str, str], EvidenceRecord],
    ) -> EvidenceRecord:
        key = (str(complaint["id"]), cluster_id, str(complaint["source"]))
        if key in existing_evidence:
            return existing_evidence[key]

        reason = (
            f"Matched deterministic cluster signals: {', '.join(matched_keywords)}"
            if matched_keywords
            else "Assigned by fallback deterministic clustering"
        )
        evidence = self.store.add_evidence(
            run_id=run_id,
            complaint_id=str(complaint["id"]),
            cluster_id=cluster_id,
            quote=self._representative_quote(complaint),
            reason=reason,
            source=str(complaint["source"]),
        )
        existing_evidence[key] = evidence
        return evidence

    def _build_pain_points_payload(
        self,
        run_id: str,
        source_artifact: ArtifactRecord,
        source_payload: dict[str, Any],
        unique_complaints: list[dict[str, Any]],
        clusters: list[PainCluster],
    ) -> dict[str, Any]:
        return {
            "schema": PAIN_POINTS_SCHEMA_NAME,
            "schema_version": PAIN_POINTS_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "source_artifact": {
                "phase": source_artifact.phase_name,
                "artifact_name": source_artifact.artifact_name,
                "path": source_artifact.path,
            },
            "input_summary": {
                "raw_records": len(source_payload.get("items", [])),
                "unique_records": len(unique_complaints),
                "successful_sources": source_payload.get("successful_sources", []),
                "failed_sources": source_payload.get("failed_sources", []),
                "degraded": source_payload.get("degraded", False),
            },
            "top_pain_ids": [cluster.cluster_id for cluster in clusters],
            "clusters": [cluster.to_dict() for cluster in clusters],
        }

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        cluster_lines = []
        for cluster in payload["clusters"]:
            quotes = "\n".join(f"  - {quote}" for quote in cluster["representative_quotes"])
            signals = "\n".join(
                f"    - EN: {item['en']}\n"
                f"      ZH: {item['zh']}"
                for item in cluster["signals_localized"]
            )
            cluster_lines.append(
                f"- `{cluster['cluster_id']}` `{cluster['severity']}` "
                f"({cluster['complaint_count']} complaints / {cluster['source_count']} sources)\n"
                f"  EN: {cluster['title_localized']['en']}: {cluster['summary_localized']['en']}\n"
                f"  ZH: {cluster['title_localized']['zh']}：{cluster['summary_localized']['zh']}\n"
                f"  Signals / 信号:\n{signals}\n"
                f"  Quotes / 原始引用:\n{quotes}"
            )
        clusters_markdown = "\n".join(cluster_lines)
        return f"""# Pain Points / 痛点聚类

- Run ID: `{payload["run_id"]}`
- Generated At: `{payload["generated_at"]}`
- Raw Records: `{payload["input_summary"]["raw_records"]}`
- Unique Records: `{payload["input_summary"]["unique_records"]}`
- Degraded Input: `{payload["input_summary"]["degraded"]}`

## Clusters / 聚类

{clusters_markdown}
"""

    def _severity(self, complaint_count: int, source_count: int) -> str:
        score = complaint_count * 2 + source_count * 2
        if score >= 10:
            return "high"
        if score >= 6:
            return "medium"
        return "low"

    def _severity_rank(self, severity: str) -> int:
        return {"high": 3, "medium": 2, "low": 1}.get(severity, 0)

    def _representative_quote(self, complaint: dict[str, Any]) -> str:
        body = str(complaint.get("body", "")).strip()
        title = str(complaint.get("title", "")).strip()
        quote = body or title
        return re.sub(r"\s+", " ", quote)[:240]

    def _normalize(self, value: str) -> str:
        return re.sub(r"\s+", " ", value.strip().lower())

    def _keyword_present(self, text: str, keyword: str) -> bool:
        if " " in keyword:
            return keyword in text
        return bool(re.search(_WORD_BOUNDARY_TEMPLATE.format(token=re.escape(keyword)), text))


def build_p03_service(project_root: Path, store: ControlPlaneStore) -> PainClusteringService:
    return PainClusteringService(project_root=project_root, store=store)
