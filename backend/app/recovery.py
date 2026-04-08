from __future__ import annotations

from typing import Any

from .store import ControlPlaneStore, utc_now


class AttemptRecoveryService:
    def __init__(self, store: ControlPlaneStore) -> None:
        self.store = store

    def recover_stale_attempts(self, *, limit: int | None = None) -> dict[str, Any]:
        stale_attempts = self.store.list_recoverable_attempts()
        if limit is not None:
            stale_attempts = stale_attempts[: max(1, int(limit))]

        items: list[dict[str, Any]] = []
        for attempt in stale_attempts:
            recovered_attempt, queue_entry, worker_lease = self.store.recover_stale_attempt(attempt.id)
            self.store.append_event(
                attempt.run_id,
                level="info",
                event_type="attempt-recovered",
                message=f"Attempt {attempt.attempt_number} recovered after stale lease.",
                detail={
                    "attempt_id": recovered_attempt.id,
                    "queue_entry_id": queue_entry.id if queue_entry is not None else "",
                    "previous_worker_id": attempt.worker_id or "",
                    "recovery_reason": "lease_expired",
                },
            )
            items.append(
                {
                    "run_id": attempt.run_id,
                    "attempt_id": recovered_attempt.id,
                    "attempt_number": recovered_attempt.attempt_number,
                    "status": recovered_attempt.status,
                    "queue_entry_id": queue_entry.id if queue_entry is not None else "",
                    "queue_status": queue_entry.status if queue_entry is not None else "",
                    "worker_lease_status": worker_lease.status if worker_lease is not None else "",
                    "previous_worker_id": attempt.worker_id or "",
                    "recovery_reason": "lease_expired",
                }
            )

        return {
            "generated_at": utc_now(),
            "recovered_count": len(items),
            "items": items,
        }


def build_attempt_recovery_service(store: ControlPlaneStore) -> AttemptRecoveryService:
    return AttemptRecoveryService(store)
