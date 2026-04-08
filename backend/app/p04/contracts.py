from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from ..localization import LocalizedText

OPPORTUNITY_REPORT_SCHEMA_NAME = "opportunity-report"
OPPORTUNITY_REPORT_SCHEMA_VERSION = "1.1.0"
SELECTED_OPPORTUNITY_SCHEMA_NAME = "selected-opportunity"
SELECTED_OPPORTUNITY_SCHEMA_VERSION = "1.1.0"
SCORING_RUBRIC_VERSION = "1.0.0"


@dataclass(slots=True)
class OpportunityScorecard:
    score: int
    reasons: list[str]
    reasons_localized: list[LocalizedText]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class OpportunityItem:
    opportunity_id: str
    cluster_id: str
    title: str
    title_localized: LocalizedText
    hypothesis: str
    hypothesis_localized: LocalizedText
    rationale: str
    rationale_localized: LocalizedText
    supported_by_template: bool
    evidence_ids: list[str]
    advocate: OpportunityScorecard
    skeptic: OpportunityScorecard
    synthesizer: OpportunityScorecard
    total_score: int
    recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class OpportunityTemplate:
    cluster_id: str
    opportunity_id: str
    title: str
    title_zh: str
    hypothesis: str
    hypothesis_zh: str
    rationale_template: str
    rationale_template_zh: str
    template_fit_score: int
    implementation_risk_score: int
    risk_reasons: tuple[str, ...]
    risk_reasons_zh: tuple[str, ...]
