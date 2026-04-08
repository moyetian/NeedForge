from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from .models import RunAttemptRecord
from .store import ControlPlaneStore

ResultT = TypeVar("ResultT")


class AttemptExecutionService:
    def __init__(self, store: ControlPlaneStore) -> None:
        self.store = store

    def execute_inline(
        self,
        run_id: str,
        operation: Callable[[RunAttemptRecord], ResultT],
        *,
        trigger: str = "manual",
        requested_phase: str | None = None,
        worker_id: str = "inline-executor",
        metadata: dict[str, Any] | None = None,
        error_code: str = "attempt_execution_failed",
    ) -> tuple[ResultT, RunAttemptRecord]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        attempt_metadata = dict(metadata or {})
        attempt = self.store.create_run_attempt(
            run_id,
            status="queued",
            trigger=trigger,
            requested_phase=requested_phase,
            metadata=attempt_metadata,
        )
        self.store.append_event(
            run_id,
            level="info",
            event_type="attempt-created",
            message=self._attempt_message(attempt, "created", requested_phase),
            detail=self._event_detail(attempt, worker_id=worker_id),
        )

        running_attempt = self.store.update_run_attempt(
            attempt.id,
            status="running",
            worker_id=worker_id,
            metadata=attempt_metadata | {"worker_id": worker_id},
        )
        if running_attempt is None:
            raise RuntimeError(f"failed to start run attempt: {attempt.id}")

        self.store.append_event(
            run_id,
            level="info",
            event_type="attempt-started",
            message=self._attempt_message(running_attempt, "started", requested_phase),
            detail=self._event_detail(running_attempt, worker_id=worker_id),
        )

        try:
            result = operation(running_attempt)
        except Exception as exc:
            failed_attempt = self.store.update_run_attempt(
                attempt.id,
                status="failed",
                worker_id=worker_id,
                error_code=error_code,
                error_message=str(exc),
                metadata=running_attempt.metadata | {"worker_id": worker_id, "last_error_code": error_code},
            )
            if failed_attempt is None:
                raise RuntimeError(f"failed to update failed run attempt: {attempt.id}") from exc
            self.store.append_event(
                run_id,
                level="error",
                event_type="attempt-failed",
                message=self._attempt_message(failed_attempt, "failed", requested_phase, reason=str(exc)),
                detail=self._event_detail(failed_attempt, worker_id=worker_id) | {"error_code": error_code},
            )
            self.store.transition_run(
                run_id,
                status="failed",
                current_phase=requested_phase or run.current_phase,
                message=f"Attempt {failed_attempt.attempt_number} failed.",
                error_code=error_code,
                error_message=str(exc),
            )
            raise

        completed_attempt = self.store.update_run_attempt(
            attempt.id,
            status="completed",
            worker_id=worker_id,
            metadata=running_attempt.metadata | {"worker_id": worker_id},
        )
        if completed_attempt is None:
            raise RuntimeError(f"failed to complete run attempt: {attempt.id}")
        self.store.append_event(
            run_id,
            level="info",
            event_type="attempt-completed",
            message=self._attempt_message(completed_attempt, "completed", requested_phase),
            detail=self._event_detail(completed_attempt, worker_id=worker_id),
        )
        return result, completed_attempt

    def _attempt_message(
        self,
        attempt: RunAttemptRecord,
        status: str,
        requested_phase: str | None,
        reason: str | None = None,
    ) -> str:
        phase_label = requested_phase or "current phase"
        message = f"Attempt {attempt.attempt_number} {status} for {phase_label}."
        if reason:
            message = f"{message[:-1]}: {reason}."
        return message

    def _event_detail(self, attempt: RunAttemptRecord, *, worker_id: str) -> dict[str, Any]:
        return {
            "attempt_id": attempt.id,
            "attempt_number": attempt.attempt_number,
            "status": attempt.status,
            "trigger": attempt.trigger,
            "requested_phase": attempt.requested_phase,
            "worker_id": worker_id,
            "metadata": attempt.metadata,
        }


def build_attempt_execution_service(store: ControlPlaneStore) -> AttemptExecutionService:
    return AttemptExecutionService(store)
