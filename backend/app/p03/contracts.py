from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..localization import LocalizedText

PAIN_POINTS_SCHEMA_NAME = "pain-points"
PAIN_POINTS_SCHEMA_VERSION = "1.1.0"


@dataclass(slots=True)
class PainCluster:
    cluster_id: str
    title: str
    title_localized: LocalizedText
    summary: str
    summary_localized: LocalizedText
    severity: str
    source_count: int
    complaint_count: int
    evidence_ids: list[str]
    complaint_ids: list[str]
    representative_quotes: list[str]
    signals: list[str]
    signals_localized: list[LocalizedText]
    sources: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ClusterRule:
    cluster_id: str
    title: str
    title_zh: str
    summary: str
    summary_zh: str
    keywords: tuple[str, ...]
    signals: tuple[str, ...]
    signals_zh: tuple[str, ...]
    priority: int


@dataclass(slots=True)
class ClusterAssignment:
    complaint_id: str
    cluster_id: str
    matched_keywords: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
