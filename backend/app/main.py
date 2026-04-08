"""NeedForge control plane API."""

from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.automation import (
    build_automation_constraints,
    resolve_automation_settings,
    validate_execution_mode,
    validate_guardrails,
    validate_required_approval_phases,
)
from app.automation_coordinator import build_automation_coordinator_service
from app.p02.service import build_live_smoke_batch_service
from app.p07.service import build_p07_service
from app.release_gate import (
    TEMPLATE_RELEASE_GATE_SCHEMA_NAME,
    TEMPLATE_RELEASE_GATE_SCHEMA_VERSION,
    TemplateReleaseGateService,
)
from app.store import ControlPlaneStore
from app.template_scaffold import (
    TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_NAME,
    TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_VERSION,
    get_template_scaffold_contract,
    list_template_scaffold_contracts,
)
from app.template_smoke_gate import (
    TEMPLATE_SMOKE_GATE_SCHEMA_NAME,
    TEMPLATE_SMOKE_GATE_SCHEMA_VERSION,
    get_template_smoke_gate_plan,
    list_template_smoke_gate_plans,
)
from app.template_registry import (
    DEFAULT_TEMPLATE_ID,
    TEMPLATE_REGISTRY_SCHEMA_NAME,
    TEMPLATE_REGISTRY_SCHEMA_VERSION,
    extract_template_id,
    get_template_definition,
    is_registered_template_id,
    list_template_definitions,
    normalize_template_id,
)
from app.template_reconciliation import TEMPLATE_RECONCILIATION_REQUIRED_PHASE

app = FastAPI(title="NeedForge", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_PROJECT_ROOT = Path(__file__).parent.parent.parent
store = ControlPlaneStore(_PROJECT_ROOT)


# ------------------------------------------------------------------
# Request / response schemas
# ------------------------------------------------------------------

class CreateRunRequest(BaseModel):
    keyword: str
    constraints: dict = {}
    execution_mode: str | None = None
    required_approval_phases: list[str] | None = None
    guardrails: dict | None = None


class RuntimeSmokeBatchRequest(BaseModel):
    run_ids: list[str] = []
    regression_set: str | None = None
    keyword: str | None = None
    limit: int = 5
    write_research_report: bool = False


class P02LiveSmokeBatchRequest(BaseModel):
    plan_name: str = "sample-keywords-live"
    output_prefix: str | None = None


class EnqueueRunRequest(BaseModel):
    requested_phase: str | None = None
    priority: int = 100
    metadata: dict = {}


class CancelRunRequest(BaseModel):
    attempt_id: str | None = None
    cancelled_by: str = "api"
    reason: str | None = None


class RetryRunRequest(BaseModel):
    attempt_id: str | None = None
    requested_phase: str | None = None
    priority: int = 100
    metadata: dict = {}


class RecoverRunRequest(BaseModel):
    attempt_id: str | None = None
    recovery_reason: str = "lease_expired"


class UpdateAutomationPolicyRequest(BaseModel):
    execution_mode: str
    required_approval_phases: list[str] | None = None
    guardrails: dict | None = None
    updated_by: str = "api"


class UpdateRunTemplateRequest(BaseModel):
    template_id: str
    updated_by: str = "api"


class CreateReviewRequest(BaseModel):
    review_type: str = "note"
    status: str = "open"
    summary: str
    detail: str = ""
    author: str = "api"
    phase_name: str | None = None
    artifact_name: str | None = None
    artifact_format: str | None = None


class AutomationDriveRequest(BaseModel):
    max_steps: int = 10


_RUN_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
_ATTEMPT_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
_ACTIVE_QUEUE_STATUSES = {"queued", "claimed"}
_INACTIVE_WORKER_STATUSES = {"idle", "expired"}

_REVIEW_TYPES = {"note", "question", "risk", "approval"}
_REVIEW_STATUSES = {"open", "resolved"}
def _normalize_timestamp_filter(value: str | None, *, end_of_day: bool = False) -> str | None:
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        raise ValueError("timestamp filter cannot be empty")
    try:
        if len(raw) == 10:
            suffix = "T23:59:59.999999+00:00" if end_of_day else "T00:00:00+00:00"
            parsed = datetime.fromisoformat(f"{raw}{suffix}")
        else:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError as exc:
        raise ValueError(f"invalid timestamp filter: {value}") from exc


def _normalize_run_constraints(raw_constraints: dict | None) -> dict:
    constraints = dict(raw_constraints or {})
    template_id = extract_template_id(constraints)
    normalized_template_id = normalize_template_id(template_id)
    if not is_registered_template_id(normalized_template_id):
        raise ValueError(f"unsupported template_id: {normalized_template_id}")
    constraints["template_id"] = normalized_template_id
    constraints.pop("template", None)
    return constraints


def _template_id_for_run(run: dict | object) -> str:
    constraints = getattr(run, "constraints", {})
    if isinstance(run, dict):
        constraints = run.get("constraints", {})
    return extract_template_id(constraints)


def _validate_template_update_allowed(run_id: str) -> None:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    active_attempts = [
        attempt for attempt in store.list_run_attempts(run_id)
        if attempt.status not in _ATTEMPT_TERMINAL_STATUSES
    ]
    if active_attempts:
        raise HTTPException(
            status_code=400,
            detail="template selection cannot change while active attempts are still running or queued",
        )


def _build_attempt_history_payload(run_id: str) -> dict:
    attempts = store.list_run_attempts(run_id)
    queue_entries = store.list_queue_entries(run_id=run_id)
    queue_by_attempt = {entry.attempt_id: entry for entry in queue_entries}

    related_worker_ids: set[str] = set()
    for attempt in attempts:
        if attempt.worker_id:
            related_worker_ids.add(attempt.worker_id)
        previous_worker_id = attempt.metadata.get("previous_worker_id")
        if isinstance(previous_worker_id, str) and previous_worker_id:
            related_worker_ids.add(previous_worker_id)
    for queue_entry in queue_entries:
        if queue_entry.worker_id:
            related_worker_ids.add(queue_entry.worker_id)

    worker_leases = [lease for lease in store.list_worker_leases() if lease.worker_id in related_worker_ids]
    worker_by_id = {lease.worker_id: lease for lease in worker_leases}

    items: list[dict] = []
    timeline: list[dict] = []
    for attempt in attempts:
        queue_entry = queue_by_attempt.get(attempt.id)
        previous_worker_id = attempt.metadata.get("previous_worker_id")
        worker_id = attempt.worker_id or (queue_entry.worker_id if queue_entry is not None else None)
        if not worker_id and isinstance(previous_worker_id, str) and previous_worker_id:
            worker_id = previous_worker_id
        worker_lease = worker_by_id.get(worker_id) if worker_id else None

        payload = attempt.to_dict()
        payload["queue_entry"] = queue_entry.to_dict() if queue_entry is not None else None
        payload["worker_lease"] = worker_lease.to_dict() if worker_lease is not None else None
        items.append(payload)

        timeline.append(
            {
                "attempt_id": attempt.id,
                "attempt_number": attempt.attempt_number,
                "status": attempt.status,
                "trigger": attempt.trigger,
                "requested_phase": attempt.requested_phase,
                "created_at": attempt.created_at,
                "started_at": attempt.started_at,
                "heartbeat_at": attempt.heartbeat_at,
                "finished_at": attempt.finished_at,
                "lease_expires_at": attempt.lease_expires_at,
                "error_code": attempt.error_code,
                "error_message": attempt.error_message,
                "queue_entry_id": queue_entry.id if queue_entry is not None else "",
                "queue_status": queue_entry.status if queue_entry is not None else "",
                "queue_priority": queue_entry.priority if queue_entry is not None else None,
                "queue_available_at": queue_entry.available_at if queue_entry is not None else None,
                "queue_claimed_at": queue_entry.claimed_at if queue_entry is not None else None,
                "worker_id": worker_id or "",
                "worker_status": worker_lease.status if worker_lease is not None else "",
                "worker_heartbeat_at": worker_lease.heartbeat_at if worker_lease is not None else None,
                "worker_lease_expires_at": worker_lease.lease_expires_at if worker_lease is not None else None,
                "recovery_reason": attempt.metadata.get("recovery_reason"),
                "retry_from_attempt_id": attempt.metadata.get("retry_from_attempt_id"),
                "retry_from_attempt_number": attempt.metadata.get("retry_from_attempt_number"),
            }
        )

    queue_status_counts: dict[str, int] = {}
    for queue_entry in queue_entries:
        queue_status_counts[queue_entry.status] = queue_status_counts.get(queue_entry.status, 0) + 1

    worker_status_counts: dict[str, int] = {}
    for worker_lease in worker_leases:
        worker_status_counts[worker_lease.status] = worker_status_counts.get(worker_lease.status, 0) + 1

    active_attempts = [attempt for attempt in attempts if attempt.status not in _ATTEMPT_TERMINAL_STATUSES]
    latest_attempt = attempts[-1] if attempts else None
    latest_queue_entry = queue_entries[-1] if queue_entries else None
    recovered_attempts = [
        attempt
        for attempt in attempts
        if attempt.status == "recovering" or attempt.metadata.get("recovery_reason")
    ]

    return {
        "items": items,
        "timeline": timeline,
        "summary": {
            "total_attempts": len(attempts),
            "active_attempts": len(active_attempts),
            "failed_attempts": len([attempt for attempt in attempts if attempt.status == "failed"]),
            "recovered_attempts": len(recovered_attempts),
            "latest_attempt_id": latest_attempt.id if latest_attempt is not None else "",
            "latest_attempt_status": latest_attempt.status if latest_attempt is not None else "",
            "latest_queue_status": latest_queue_entry.status if latest_queue_entry is not None else "",
        },
        "queue": {
            "items": [entry.to_dict() for entry in queue_entries],
            "total_entries": len(queue_entries),
            "active_entries": len([entry for entry in queue_entries if entry.status in _ACTIVE_QUEUE_STATUSES]),
            "status_counts": queue_status_counts,
        },
        "workers": {
            "items": [lease.to_dict() for lease in worker_leases],
            "total_workers": len(worker_leases),
            "active_workers": len(
                [lease for lease in worker_leases if lease.status not in _INACTIVE_WORKER_STATUSES]
            ),
            "expired_workers": len([lease for lease in worker_leases if lease.status == "expired"]),
            "status_counts": worker_status_counts,
        },
    }


def _build_run_history_item(run) -> dict:
    attempts_payload = _build_attempt_history_payload(run.id)
    latest_attempt = attempts_payload["items"][-1] if attempts_payload["items"] else None
    latest_queue_entry = attempts_payload["queue"]["items"][-1] if attempts_payload["queue"]["items"] else None
    return {
        **run.to_dict(),
        "template_id": _template_id_for_run(run),
        "automation": resolve_automation_settings(run.constraints, current_phase=run.current_phase),
        "latest_attempt": latest_attempt,
        "latest_queue_entry": latest_queue_entry,
        "ops": {
            "attempt_count": attempts_payload["summary"]["total_attempts"],
            "active_attempt_count": attempts_payload["summary"]["active_attempts"],
            "failed_attempt_count": attempts_payload["summary"]["failed_attempts"],
            "queue_depth": attempts_payload["queue"]["active_entries"],
            "active_worker_count": attempts_payload["workers"]["active_workers"],
            "latest_attempt_status": attempts_payload["summary"]["latest_attempt_status"],
            "latest_queue_status": attempts_payload["summary"]["latest_queue_status"],
        },
    }


def _build_run_view_payload(run_id: str) -> dict:
    view = store.get_run_view(run_id)
    if view is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return view.to_dict() | {
        "automation": resolve_automation_settings(view.run.constraints, current_phase=view.run.current_phase),
        "ops": _build_attempt_history_payload(run_id),
    }


def _validate_review_payload(run_id: str, body: CreateReviewRequest) -> tuple[str, str]:
    review_type = body.review_type.strip().lower()
    if review_type not in _REVIEW_TYPES:
        raise HTTPException(status_code=400, detail=f"unsupported review_type: {review_type}")
    status = body.status.strip().lower()
    if status not in _REVIEW_STATUSES:
        raise HTTPException(status_code=400, detail=f"unsupported review_status: {status}")
    if not body.summary.strip():
        raise HTTPException(status_code=400, detail="summary cannot be empty")
    if body.artifact_name and not body.phase_name:
        raise HTTPException(status_code=400, detail="phase_name is required when artifact_name is provided")
    if body.artifact_name:
        artifacts = store.list_artifacts(run_id)
        matched = [
            artifact
            for artifact in artifacts
            if artifact.phase_name == (body.phase_name or "")
            and artifact.artifact_name == body.artifact_name
            and artifact.format == (body.artifact_format or artifact.format)
        ]
        if not matched:
            raise HTTPException(status_code=400, detail="artifact target does not belong to the selected run")
    return review_type, status


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/templates")
def list_templates() -> dict:
    items = [item.to_dict() for item in list_template_definitions()]
    return {
        "items": items,
        "summary": {
            "schema": TEMPLATE_REGISTRY_SCHEMA_NAME,
            "schema_version": TEMPLATE_REGISTRY_SCHEMA_VERSION,
            "total_templates": len(items),
            "default_template_id": DEFAULT_TEMPLATE_ID,
            "available_generation_templates": len(
                [item for item in items if item["generation_status"] == "available"]
            ),
            "planned_templates": len([item for item in items if item["lifecycle"] == "planned"]),
        },
    }


@app.get("/api/templates/{template_id}")
def get_template(template_id: str) -> dict:
    item = get_template_definition(template_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"item": item.to_dict()}


@app.get("/api/scaffold-contracts")
def list_scaffold_contracts() -> dict:
    items = [item.to_dict() for item in list_template_scaffold_contracts()]
    return {
        "items": items,
        "summary": {
            "schema": TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_NAME,
            "schema_version": TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_VERSION,
            "total_templates": len(items),
            "available_contracts": len([item for item in items if item["status"] == "available"]),
            "planned_contracts": len([item for item in items if item["status"] == "planned"]),
        },
    }


@app.get("/api/templates/{template_id}/scaffold-contract")
def get_scaffold_contract(template_id: str) -> dict:
    item = get_template_scaffold_contract(template_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"item": item.to_dict()}


@app.get("/api/smoke-gates")
def list_smoke_gates() -> dict:
    items = [item.to_dict() for item in list_template_smoke_gate_plans()]
    return {
        "items": items,
        "summary": {
            "schema": TEMPLATE_SMOKE_GATE_SCHEMA_NAME,
            "schema_version": TEMPLATE_SMOKE_GATE_SCHEMA_VERSION,
            "total_templates": len(items),
            "available_gate_plans": len([item for item in items if item["status"] == "available"]),
            "planned_gate_plans": len([item for item in items if item["status"] == "planned"]),
        },
    }


@app.get("/api/templates/{template_id}/smoke-gate")
def get_smoke_gate(template_id: str) -> dict:
    item = get_template_smoke_gate_plan(template_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"item": item.to_dict()}


@app.get("/api/release-gates")
def list_release_gates() -> dict:
    items = TemplateReleaseGateService(store).list_release_gates()
    return {
        "items": items,
        "summary": {
            "schema": TEMPLATE_RELEASE_GATE_SCHEMA_NAME,
            "schema_version": TEMPLATE_RELEASE_GATE_SCHEMA_VERSION,
            "total_templates": len(items),
            "passed_templates": len([item for item in items if item["overall_status"] == "passed"]),
            "planned_templates": len([item for item in items if item["overall_status"] == "planned"]),
            "missing_templates": len([item for item in items if item["overall_status"] == "missing"]),
        },
    }


@app.get("/api/release-gates/{template_id}")
def get_release_gate(template_id: str) -> dict:
    try:
        item = TemplateReleaseGateService(store).get_release_gate(template_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Template not found") from exc
    return {"item": item}


@app.post("/api/runs", status_code=201)
def create_run(body: CreateRunRequest) -> dict:
    try:
        constraints = _normalize_run_constraints(body.constraints)
        if body.execution_mode is not None or body.required_approval_phases is not None or body.guardrails is not None:
            constraints = build_automation_constraints(
                constraints,
                execution_mode=body.execution_mode or "manual",
                required_approval_phases=body.required_approval_phases,
                guardrails=body.guardrails,
                updated_by="create_run",
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    run = store.create_run(keyword=body.keyword, constraints=constraints)
    return {
        "item": run.to_dict() | {"automation": resolve_automation_settings(run.constraints, current_phase=run.current_phase)}
    }


@app.get("/api/runs")
def list_runs(
    keyword: str | None = None,
    status: str | None = None,
    current_phase: str | None = None,
    created_after: str | None = None,
    created_before: str | None = None,
    updated_after: str | None = None,
    updated_before: str | None = None,
    template_id: str | None = None,
    limit: int = 50,
) -> dict:
    if limit <= 0:
        raise HTTPException(status_code=400, detail="limit must be greater than 0")
    try:
        normalized_created_after = _normalize_timestamp_filter(created_after)
        normalized_created_before = _normalize_timestamp_filter(created_before, end_of_day=True)
        normalized_updated_after = _normalize_timestamp_filter(updated_after)
        normalized_updated_before = _normalize_timestamp_filter(updated_before, end_of_day=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    runs = store.list_runs(
        keyword=keyword,
        status=status,
        current_phase=current_phase,
        created_after=normalized_created_after,
        created_before=normalized_created_before,
        updated_after=normalized_updated_after,
        updated_before=normalized_updated_before,
        template_id=template_id,
        limit=limit,
    )
    items = [_build_run_history_item(run) for run in runs]

    status_counts: dict[str, int] = {}
    phase_counts: dict[str, int] = {}
    template_counts: dict[str, int] = {}
    for item in items:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
        phase_counts[item["current_phase"]] = phase_counts.get(item["current_phase"], 0) + 1
        template_counts[item["template_id"]] = template_counts.get(item["template_id"], 0) + 1

    return {
        "items": items,
        "summary": {
            "total_runs": len(items),
            "active_runs": len([item for item in items if item["status"] not in _RUN_TERMINAL_STATUSES]),
            "status_counts": status_counts,
            "phase_counts": phase_counts,
            "template_counts": template_counts,
            "filters": {
                "keyword": keyword or "",
                "status": status or "",
                "current_phase": current_phase or "",
                "created_after": normalized_created_after or "",
                "created_before": normalized_created_before or "",
                "updated_after": normalized_updated_after or "",
                "updated_before": normalized_updated_before or "",
                "template_id": template_id or "",
                "limit": limit,
            },
        },
    }


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    return {"item": _build_run_view_payload(run_id)}


@app.get("/api/runs/{run_id}/reviews")
def list_run_reviews(run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    items = [item.to_dict() for item in store.list_run_reviews(run_id)]
    return {
        "items": items,
        "summary": {
            "total_reviews": len(items),
            "open_reviews": len([item for item in items if item["status"] == "open"]),
            "resolved_reviews": len([item for item in items if item["status"] == "resolved"]),
            "artifact_scoped_reviews": len([item for item in items if item["artifact_name"]]),
        },
    }


@app.post("/api/runs/{run_id}/reviews", status_code=201)
def create_run_review(run_id: str, body: CreateReviewRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    review_type, status = _validate_review_payload(run_id, body)
    review = store.create_run_review(
        run_id,
        review_type=review_type,
        status=status,
        summary=body.summary.strip(),
        detail=body.detail.strip(),
        author=body.author.strip() or "api",
        phase_name=body.phase_name.strip() if body.phase_name else None,
        artifact_name=body.artifact_name.strip() if body.artifact_name else None,
        artifact_format=body.artifact_format.strip() if body.artifact_format else None,
    )
    store.append_event(
        run_id,
        level="info",
        event_type="run-review-created",
        message=f"Review added by {review.author or 'api'}.",
        detail={
            "review_id": review.id,
            "review_type": review.review_type,
            "status": review.status,
            "phase_name": review.phase_name or "",
            "artifact_name": review.artifact_name or "",
            "artifact_format": review.artifact_format or "",
        },
    )
    return {"item": review.to_dict()}


@app.get("/api/runs/{run_id}/attempts")
def list_run_attempts(run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return _build_attempt_history_payload(run_id)


@app.post("/api/runs/{run_id}/enqueue", status_code=201)
def enqueue_run(run_id: str, body: EnqueueRunRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    attempt, queue_entry = store.enqueue_run(
        run_id,
        trigger="manual",
        requested_phase=body.requested_phase,
        priority=body.priority,
        metadata=body.metadata,
    )
    store.append_event(
        run_id,
        level="info",
        event_type="attempt-enqueued",
        message=f"Attempt {attempt.attempt_number} enqueued for {attempt.requested_phase or run.current_phase}.",
        detail={"attempt_id": attempt.id, "queue_entry_id": queue_entry.id},
    )
    return {"item": {"attempt": attempt.to_dict(), "queue_entry": queue_entry.to_dict()}}


@app.post("/api/runs/{run_id}/cancel")
def cancel_run(run_id: str, body: CancelRunRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        attempt, queue_entry, worker_lease = store.cancel_attempt(
            run_id,
            attempt_id=body.attempt_id,
            cancelled_by=body.cancelled_by,
            reason=body.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.append_event(
        run_id,
        level="info",
        event_type="attempt-cancelled",
        message=f"Attempt {attempt.attempt_number} cancelled by {body.cancelled_by}.",
        detail={"attempt_id": attempt.id, "queue_entry_id": queue_entry.id if queue_entry is not None else ""},
    )
    return {
        "item": {
            "attempt": attempt.to_dict(),
            "queue_entry": queue_entry.to_dict() if queue_entry is not None else None,
            "worker_lease": worker_lease.to_dict() if worker_lease is not None else None,
        }
    }


@app.post("/api/runs/{run_id}/retry", status_code=201)
def retry_run(run_id: str, body: RetryRunRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        attempt, queue_entry = store.retry_run(
            run_id,
            attempt_id=body.attempt_id,
            requested_phase=body.requested_phase,
            priority=body.priority,
            metadata=body.metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.append_event(
        run_id,
        level="info",
        event_type="attempt-retried",
        message=f"Attempt {attempt.attempt_number} retried for {attempt.requested_phase or run.current_phase}.",
        detail={"attempt_id": attempt.id, "queue_entry_id": queue_entry.id},
    )
    return {"item": {"attempt": attempt.to_dict(), "queue_entry": queue_entry.to_dict()}}


@app.post("/api/runs/{run_id}/recover")
def recover_run(run_id: str, body: RecoverRunRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    recoverable_attempts = [attempt for attempt in store.list_recoverable_attempts() if attempt.run_id == run_id]
    recoverable_by_id = {attempt.id: attempt for attempt in recoverable_attempts}
    if body.attempt_id:
        target_attempt = recoverable_by_id.get(body.attempt_id)
        if target_attempt is None:
            raise HTTPException(status_code=400, detail="attempt is not stale or not recoverable")
    else:
        target_attempt = recoverable_attempts[-1] if recoverable_attempts else None
        if target_attempt is None:
            raise HTTPException(status_code=400, detail="no stale attempts available to recover")

    try:
        attempt, queue_entry, worker_lease = store.recover_stale_attempt(
            target_attempt.id,
            recovery_reason=body.recovery_reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.append_event(
        run_id,
        level="info",
        event_type="attempt-recovered",
        message=f"Attempt {attempt.attempt_number} recovered by operator.",
        detail={
            "attempt_id": attempt.id,
            "queue_entry_id": queue_entry.id if queue_entry is not None else "",
            "previous_worker_id": target_attempt.worker_id or "",
            "recovery_reason": body.recovery_reason,
        },
    )
    return {
        "item": {
            "attempt": attempt.to_dict(),
            "queue_entry": queue_entry.to_dict() if queue_entry is not None else None,
            "worker_lease": worker_lease.to_dict() if worker_lease is not None else None,
        }
    }


@app.post("/api/runs/{run_id}/automation-policy")
def update_automation_policy(run_id: str, body: UpdateAutomationPolicyRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        execution_mode = validate_execution_mode(body.execution_mode)
        required_approval_phases = validate_required_approval_phases(body.required_approval_phases)
        guardrails = validate_guardrails(body.guardrails)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    updated_run = store.update_run_automation_settings(
        run_id,
        execution_mode=execution_mode,
        required_approval_phases=required_approval_phases,
        guardrails=guardrails,
        updated_by=body.updated_by,
    )
    if updated_run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    store.append_event(
        run_id,
        level="info",
        event_type="automation-policy-updated",
        message=f"Automation mode updated to {execution_mode}.",
        detail={
            "mode": execution_mode,
            "required_approval_phases": required_approval_phases
            if required_approval_phases is not None
            else [],
            "guardrails": guardrails or {},
            "updated_by": body.updated_by,
        },
    )
    return {
        "item": {
            "run": updated_run.to_dict(),
            "automation": resolve_automation_settings(
                updated_run.constraints,
                current_phase=updated_run.current_phase,
            ),
        }
    }


@app.post("/api/runs/{run_id}/template")
def update_run_template(run_id: str, body: UpdateRunTemplateRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    try:
        normalized_template_id = normalize_template_id(body.template_id)
        if not is_registered_template_id(normalized_template_id):
            raise ValueError(f"unsupported template_id: {normalized_template_id}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    current_template_id = _template_id_for_run(run)
    if normalized_template_id == current_template_id:
        template = get_template_definition(normalized_template_id)
        assert template is not None
        return {
            "item": {
                "run": run.to_dict(),
                "template": template.to_dict(),
                "changed": False,
            }
        }

    _validate_template_update_allowed(run_id)
    updated_run = store.update_run_template_selection(
        run_id,
        template_id=normalized_template_id,
        updated_by=body.updated_by,
    )
    if updated_run is None:
        raise HTTPException(status_code=404, detail="Run not found")

    template = get_template_definition(normalized_template_id)
    assert template is not None
    store.append_event(
        run_id,
        level="info",
        event_type="template-selection-updated",
        message=f"Template selection updated to {normalized_template_id}.",
        detail={
            "previous_template_id": current_template_id,
            "template_id": normalized_template_id,
            "updated_by": body.updated_by,
            "required_reconciliation_phase": TEMPLATE_RECONCILIATION_REQUIRED_PHASE,
        },
    )
    return {
        "item": {
            "run": updated_run.to_dict(),
            "template": template.to_dict(),
            "changed": True,
        }
    }


@app.post("/api/runs/{run_id}/automation-drive")
def automation_drive_run(run_id: str, body: AutomationDriveRequest) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        payload = build_automation_coordinator_service(_PROJECT_ROOT, store).drive_run(
            run_id,
            max_steps=body.max_steps,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": payload}


@app.get("/api/runs/{run_id}/artifacts")
def list_artifacts(run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"items": [a.to_dict() for a in store.list_artifacts(run_id)]}


@app.get("/api/runs/{run_id}/artifacts/content")
def list_artifact_contents(run_id: str, format_name: str | None = None) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"items": store.list_artifact_contents(run_id, format_name=format_name)}


@app.post("/api/runs/{run_id}/runtime-smoke")
def run_runtime_smoke(run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        result = build_p07_service(_PROJECT_ROOT, store).runtime_smoke(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": result}


@app.post("/api/runtime-smoke/batch")
def run_runtime_smoke_batch(body: RuntimeSmokeBatchRequest) -> dict:
    try:
        result = build_p07_service(_PROJECT_ROOT, store).runtime_smoke_batch(
            run_ids=body.run_ids,
            regression_set=body.regression_set,
            keyword=body.keyword,
            limit=body.limit,
            write_research_report=body.write_research_report,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": result}


@app.get("/api/runtime-smoke/regression-sets")
def list_runtime_smoke_regression_sets() -> dict:
    return {"items": build_p07_service(_PROJECT_ROOT, store).list_runtime_smoke_regression_sets()}


@app.get("/api/p02/live-smoke/plans")
def list_p02_live_smoke_plans() -> dict:
    return {"items": build_live_smoke_batch_service(_PROJECT_ROOT, store).list_plans()}


@app.post("/api/p02/live-smoke/batch")
def run_p02_live_smoke_batch(body: P02LiveSmokeBatchRequest) -> dict:
    try:
        result = build_live_smoke_batch_service(_PROJECT_ROOT, store).run_plan(
            plan_name=body.plan_name,
            output_prefix=body.output_prefix,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": result}
