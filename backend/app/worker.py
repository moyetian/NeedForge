from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, TypeVar

from .models import RunAttemptRecord
from .store import ControlPlaneStore

ResultT = TypeVar("ResultT")


class AttemptWorkerService:
    def __init__(self, store: ControlPlaneStore) -> None:
        self.store = store

    def process_next(
        self,
        *,
        worker_id: str,
        handler: Callable[[RunAttemptRecord], ResultT],
        lease_duration_seconds: int = 60,
        metadata: dict[str, Any] | None = None,
        error_code: str = "worker_execution_failed",
    ) -> dict[str, Any] | None:
        lease_expires_at = self._lease_deadline(lease_duration_seconds)
        claimed = self.store.claim_next_queue_entry(
            worker_id,
            lease_expires_at=lease_expires_at,
            metadata=metadata,
        )
        if claimed is None:
            self.store.upsert_worker_lease(
                worker_id,
                status="idle",
                lease_expires_at=lease_expires_at,
                metadata=(metadata or {}) | {"state": "idle"},
            )
            return None

        queue_entry, attempt = claimed
        self.store.append_event(
            attempt.run_id,
            level="info",
            event_type="attempt-claimed",
            message=f"Attempt {attempt.attempt_number} claimed by {worker_id}.",
            detail={
                "attempt_id": attempt.id,
                "queue_entry_id": queue_entry.id,
                "worker_id": worker_id,
                "requested_phase": attempt.requested_phase,
            },
        )

        try:
            result = handler(attempt)
        except Exception as exc:
            failed_attempt, failed_queue, worker_lease = self.store.fail_attempt(
                attempt.id,
                worker_id=worker_id,
                error_code=error_code,
                error_message=str(exc),
                metadata=metadata,
            )
            self.store.append_event(
                attempt.run_id,
                level="error",
                event_type="attempt-failed",
                message=f"Attempt {failed_attempt.attempt_number} failed in worker loop: {exc}.",
                detail={
                    "attempt_id": failed_attempt.id,
                    "queue_entry_id": failed_queue.id if failed_queue is not None else "",
                    "worker_id": worker_id,
                    "error_code": error_code,
                },
            )
            raise

        completed_attempt, completed_queue, worker_lease = self.store.complete_attempt(
            attempt.id,
            worker_id=worker_id,
            metadata=metadata,
        )
        self.store.append_event(
            attempt.run_id,
            level="info",
            event_type="attempt-completed",
            message=f"Attempt {completed_attempt.attempt_number} completed in worker loop.",
            detail={
                "attempt_id": completed_attempt.id,
                "queue_entry_id": completed_queue.id if completed_queue is not None else "",
                "worker_id": worker_id,
            },
        )
        return {
            "result": result,
            "attempt": completed_attempt.to_dict(),
            "queue_entry": completed_queue.to_dict() if completed_queue is not None else None,
            "worker_lease": worker_lease.to_dict(),
        }

    def heartbeat(
        self,
        attempt_id: str,
        *,
        worker_id: str,
        lease_duration_seconds: int = 60,
        metadata: dict[str, Any] | None = None,
    ) -> RunAttemptRecord | None:
        lease_expires_at = self._lease_deadline(lease_duration_seconds)
        attempt = self.store.heartbeat_attempt(
            attempt_id,
            worker_id=worker_id,
            lease_expires_at=lease_expires_at,
            metadata=metadata,
        )
        if attempt is None:
            return None
        self.store.append_event(
            attempt.run_id,
            level="info",
            event_type="attempt-heartbeat",
            message=f"Attempt {attempt.attempt_number} heartbeat refreshed by {worker_id}.",
            detail={
                "attempt_id": attempt.id,
                "worker_id": worker_id,
                "lease_expires_at": attempt.lease_expires_at,
            },
        )
        return attempt

    def _lease_deadline(self, lease_duration_seconds: int) -> str:
        if lease_duration_seconds < 1:
            raise ValueError("lease_duration_seconds must be >= 1")
        return (datetime.now(timezone.utc) + timedelta(seconds=lease_duration_seconds)).isoformat()


def build_attempt_worker_service(store: ControlPlaneStore) -> AttemptWorkerService:
    return AttemptWorkerService(store)
