#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Operate on M002 run attempts from the local control-plane store.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List attempt history for a run.")
    list_parser.add_argument("--run-id", required=True, help="Run id to inspect.")

    enqueue_parser = subparsers.add_parser("enqueue", help="Enqueue a run into the durable queue.")
    enqueue_parser.add_argument("--run-id", required=True, help="Run id to enqueue.")
    enqueue_parser.add_argument("--requested-phase", help="Optional target phase for the queued attempt.")
    enqueue_parser.add_argument("--priority", type=int, default=100, help="Queue priority, lower is earlier.")

    cancel_parser = subparsers.add_parser("cancel", help="Cancel the latest or specified active attempt.")
    cancel_parser.add_argument("--run-id", required=True, help="Run id that owns the attempt.")
    cancel_parser.add_argument("--attempt-id", help="Optional attempt id; defaults to latest attempt.")
    cancel_parser.add_argument("--reason", default="cancelled from CLI", help="Cancellation reason.")

    retry_parser = subparsers.add_parser("retry", help="Retry a terminal attempt by creating a new queued attempt.")
    retry_parser.add_argument("--run-id", required=True, help="Run id that owns the attempt.")
    retry_parser.add_argument("--attempt-id", help="Optional source attempt id; defaults to latest attempt.")
    retry_parser.add_argument("--requested-phase", help="Optional phase override for the new queued attempt.")
    retry_parser.add_argument("--priority", type=int, default=100, help="Queue priority, lower is earlier.")

    return parser.parse_args()


def main() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)

    if args.command == "list":
        attempts = store.list_run_attempts(args.run_id)
        queue_entries = {entry.attempt_id: entry for entry in store.list_queue_entries(run_id=args.run_id)}
        payload = {
            "run_id": args.run_id,
            "attempts": [
                attempt.to_dict() | {"queue_entry": queue_entries.get(attempt.id).to_dict() if attempt.id in queue_entries else None}
                for attempt in attempts
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.command == "enqueue":
        attempt, queue_entry = store.enqueue_run(
            args.run_id,
            requested_phase=args.requested_phase,
            priority=args.priority,
            metadata={"triggered_by": "cli"},
        )
        print(json.dumps({"attempt": attempt.to_dict(), "queue_entry": queue_entry.to_dict()}, indent=2, ensure_ascii=False))
        return 0

    if args.command == "cancel":
        attempt, queue_entry, worker_lease = store.cancel_attempt(
            args.run_id,
            attempt_id=args.attempt_id,
            cancelled_by="cli",
            reason=args.reason,
        )
        print(
            json.dumps(
                {
                    "attempt": attempt.to_dict(),
                    "queue_entry": queue_entry.to_dict() if queue_entry is not None else None,
                    "worker_lease": worker_lease.to_dict() if worker_lease is not None else None,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    attempt, queue_entry = store.retry_run(
        args.run_id,
        attempt_id=args.attempt_id,
        requested_phase=args.requested_phase,
        priority=args.priority,
        metadata={"triggered_by": "cli"},
    )
    print(json.dumps({"attempt": attempt.to_dict(), "queue_entry": queue_entry.to_dict()}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
