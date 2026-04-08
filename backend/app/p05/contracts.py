from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..localization import LocalizedText

PRD_SCHEMA_NAME = "prd"
PRD_SCHEMA_VERSION = "1.2.0"
FEATURE_MAP_SCHEMA_NAME = "feature-map"
FEATURE_MAP_SCHEMA_VERSION = "1.2.0"


@dataclass(slots=True)
class FeatureSpec:
    feature_id: str
    name: str
    name_localized: LocalizedText
    priority: str
    capability: str
    supported_by_template: bool
    evidence_ids: list[str]
    acceptance_checks: list[str]
    acceptance_checks_localized: list[LocalizedText]
    rationale: str
    rationale_localized: LocalizedText
    blocked_reason: str | None = None
    blocked_reason_localized: LocalizedText | None = None
    status: str = "proposed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FeatureTemplate:
    feature_id: str
    name: str
    name_zh: str
    priority: str
    capability: str
    rationale: str
    rationale_zh: str
    acceptance_checks: tuple[str, ...]
    acceptance_checks_zh: tuple[str, ...]
    blocked_reason: str | None = None
    blocked_reason_zh: str | None = None


@dataclass(slots=True)
class PrdDocument:
    run_id: str
    selected_opportunity_id: str
    product_name: str
    product_name_localized: LocalizedText
    product_thesis: str
    product_thesis_localized: LocalizedText
    target_user: str
    target_user_localized: LocalizedText
    problem_statement: str
    problem_statement_localized: LocalizedText
    goals: list[str]
    goals_localized: list[LocalizedText]
    non_goals: list[str]
    non_goals_localized: list[LocalizedText]
    p0_feature_ids: list[str]
    p1_feature_ids: list[str]
    blocked_feature_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
