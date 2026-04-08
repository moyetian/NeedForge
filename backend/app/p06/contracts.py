from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..localization import LocalizedText

VALIDATION_REPORT_SCHEMA_NAME = "validation-report"
VALIDATION_REPORT_SCHEMA_VERSION = "1.1.0"


@dataclass(slots=True)
class ValidationCheck:
    name: str
    name_localized: LocalizedText
    status: str
    detail: str
    detail_localized: LocalizedText

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ScaffoldManifest:
    template_id: str
    scaffold_contract_id: str
    run_id: str
    selected_opportunity_id: str
    product_name: str
    product_name_localized: LocalizedText
    product_thesis: str
    product_thesis_localized: LocalizedText
    included_feature_ids: list[str]
    blocked_feature_ids: list[str]
    excluded_feature_ids: list[str]
    evidence_ids: list[str]
    required_env_vars: list[str] = field(default_factory=list)
    supabase_features: list[str] = field(default_factory=list)
    guardrails: list[str] = field(default_factory=list)
    guardrails_localized: list[LocalizedText] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
