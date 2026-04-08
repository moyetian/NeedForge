from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

COMPLAINT_RECORD_SCHEMA_NAME = "complaint-record"
COMPLAINT_RECORD_SCHEMA_VERSION = "1.0.0"
COMPLAINT_RECORDS_SCHEMA_NAME = "complaint-records"
COMPLAINT_RECORDS_SCHEMA_VERSION = "1.0.0"
SOURCE_COLLECTION_REPORT_SCHEMA_NAME = "source-collection-report"
SOURCE_COLLECTION_REPORT_SCHEMA_VERSION = "1.0.0"
SOURCE_CANDIDATES_DEBUG_SCHEMA_NAME = "source-candidates-debug"
SOURCE_CANDIDATES_DEBUG_SCHEMA_VERSION = "1.0.0"
DEFAULT_SOURCES = ("google-play", "reddit", "hn-algolia")
MIN_SUCCESS_SOURCES = 2

ERROR_CODE_EMPTY_RESULT = "empty_result"
ERROR_CODE_INVALID_PAYLOAD = "invalid_payload"
ERROR_CODE_NETWORK_ERROR = "network_error"
ERROR_CODE_RATE_LIMITED = "rate_limited"
ERROR_CODE_SOURCE_UNAVAILABLE = "source_unavailable"
ERROR_CODE_MINIMUM_SOURCES_NOT_MET = "minimum_sources_not_met"

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", value.strip().lower())
    return collapsed


@dataclass(slots=True)
class ComplaintRecord:
    id: str
    source: str
    source_url: str
    app_or_topic: str
    rating_or_signal: str
    created_at: str
    title: str
    body: str
    normalized_text: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SourceCollectionEntry:
    source: str
    status: str
    record_count: int
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SourceCandidateDebug:
    source: str
    candidate_id: str
    title: str
    body_excerpt: str
    source_url: str
    status: str
    scores: dict[str, int]
    reasons: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SourceCollectResult:
    records: list[ComplaintRecord]
    debug_candidates: list[SourceCandidateDebug] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "records": [record.to_dict() for record in self.records],
            "debug_candidates": [candidate.to_dict() for candidate in self.debug_candidates],
        }


class SourceCollectionError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False,
        debug_candidates: list[SourceCandidateDebug] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.debug_candidates = debug_candidates or []
