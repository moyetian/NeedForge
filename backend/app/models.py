from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

JSONDict = dict[str, Any]


@dataclass(slots=True)
class RunRecord:
    id: str
    keyword: str
    constraints: JSONDict
    status: str
    current_phase: str
    created_at: str
    updated_at: str
    last_error_code: str | None = None
    last_error_message: str | None = None

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class PhaseState:
    phase_name: str
    status: str
    detail: JSONDict
    started_at: str | None = None
    finished_at: str | None = None

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class ArtifactRecord:
    id: str
    run_id: str
    phase_name: str
    artifact_name: str
    format: str
    schema_name: str
    schema_version: str
    path: str
    created_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class EvidenceRecord:
    id: str
    run_id: str
    complaint_id: str
    cluster_id: str
    quote: str
    reason: str
    source: str
    created_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class DecisionRecord:
    id: str
    run_id: str
    phase_name: str
    decision_key: str
    decision_value: str
    rationale: str
    created_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class EventRecord:
    id: str
    run_id: str
    level: str
    event_type: str
    message: str
    detail: JSONDict
    created_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class ReviewRecord:
    id: str
    run_id: str
    review_type: str
    status: str
    summary: str
    detail: str
    author: str
    phase_name: str | None
    artifact_name: str | None
    artifact_format: str | None
    created_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class RunAttemptRecord:
    id: str
    run_id: str
    attempt_number: int
    status: str
    trigger: str
    requested_phase: str | None
    worker_id: str | None
    created_at: str
    started_at: str | None
    heartbeat_at: str | None
    finished_at: str | None
    lease_expires_at: str | None
    error_code: str | None
    error_message: str | None
    metadata: JSONDict

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class QueueEntryRecord:
    id: str
    run_id: str
    attempt_id: str
    status: str
    priority: int
    available_at: str
    claimed_at: str | None
    worker_id: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class WorkerLeaseRecord:
    worker_id: str
    status: str
    run_id: str | None
    attempt_id: str | None
    heartbeat_at: str
    lease_expires_at: str
    metadata: JSONDict
    created_at: str
    updated_at: str

    def to_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class RunDetail:
    run: RunRecord
    phases: list[PhaseState]
    artifacts: list[ArtifactRecord]
    evidences: list[EvidenceRecord]
    decisions: list[DecisionRecord]
    events: list[EventRecord]
    reviews: list[ReviewRecord]

    def to_dict(self) -> JSONDict:
        return {
            "run": self.run.to_dict(),
            "phases": [phase.to_dict() for phase in self.phases],
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "evidences": [evidence.to_dict() for evidence in self.evidences],
            "decisions": [decision.to_dict() for decision in self.decisions],
            "events": [event.to_dict() for event in self.events],
            "reviews": [review.to_dict() for review in self.reviews],
        }


@dataclass(slots=True)
class RunView:
    run: RunRecord
    phases: list[PhaseState]
    artifacts: list[ArtifactRecord]
    evidences: list[EvidenceRecord]
    decisions: list[DecisionRecord]
    events: list[EventRecord]
    reviews: list[ReviewRecord]

    def to_dict(self) -> JSONDict:
        return {
            "run": self.run.to_dict(),
            "phases": [phase.to_dict() for phase in self.phases],
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "evidences": [evidence.to_dict() for evidence in self.evidences],
            "decisions": [decision.to_dict() for decision in self.decisions],
            "events": [event.to_dict() for event in self.events],
            "reviews": [review.to_dict() for review in self.reviews],
        }
