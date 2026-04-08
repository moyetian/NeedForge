"""ControlPlaneStore: SQLite-backed persistence for runs, phases, and artifacts."""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.models import (
    ArtifactRecord,
    DecisionRecord,
    EvidenceRecord,
    EventRecord,
    PhaseState,
    QueueEntryRecord,
    ReviewRecord,
    RunDetail,
    RunAttemptRecord,
    RunRecord,
    RunView,
    WorkerLeaseRecord,
)
from .automation import build_automation_constraints
from .template_reconciliation import (
    TEMPLATE_RECONCILIATION_BASE_PHASE,
    TEMPLATE_RECONCILIATION_REQUIRED_PHASE,
    normalize_requested_phase_for_template,
    phase_at_or_after,
)
from .template_registry import extract_template_id

PHASES = ["P01", "P02", "P03", "P04", "P05", "P06", "P07"]


def utc_now() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


class ControlPlaneStore:
    def __init__(self, db_path: str | Path) -> None:
        raw_path = Path(db_path)
        if raw_path.suffix in {".db", ".sqlite3"}:
            self._db_path = raw_path
            self.root = raw_path.parent.parent if raw_path.parent.name == "data" else raw_path.parent
        else:
            self.root = raw_path
            legacy_db = self.root / "data" / "control_plane.sqlite3"
            default_db = self.root / "data" / "needforge.db"
            self._db_path = legacy_db if legacy_db.exists() else default_db
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._schema_cache: dict[str, set[str]] = {}

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)

        class Row(sqlite3.Row):
            def get(self, key, default=None):
                return self[key] if key in self.keys() else default

        conn.row_factory = Row
        return conn

    def _table_columns(self, table_name: str) -> set[str]:
        cached = self._schema_cache.get(table_name)
        if cached is not None:
            return cached
        with self._connect() as conn:
            rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        columns = {str(row["name"]) for row in rows}
        self._schema_cache[table_name] = columns
        return columns

    def _column_name(self, table_name: str, preferred: str, legacy: str | None = None) -> str:
        columns = self._table_columns(table_name)
        if preferred in columns:
            return preferred
        if legacy is not None and legacy in columns:
            return legacy
        return preferred

    def close(self) -> None:
        """Close any pooled connections (no-op for per-call connections)."""
        pass

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    id            TEXT PRIMARY KEY,
                    keyword       TEXT NOT NULL,
                    constraints   TEXT NOT NULL DEFAULT '{}',
                    status        TEXT NOT NULL DEFAULT 'pending',
                    current_phase TEXT NOT NULL DEFAULT 'P01',
                    created_at    TEXT NOT NULL,
                    updated_at    TEXT NOT NULL,
                    last_error_code TEXT,
                    last_error_message TEXT
                );

                CREATE TABLE IF NOT EXISTS phases (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id      TEXT NOT NULL REFERENCES runs(id),
                    phase       TEXT NOT NULL,
                    status      TEXT NOT NULL DEFAULT 'pending',
                    summary     TEXT NOT NULL DEFAULT '',
                    started_at  TEXT,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS artifacts (
                    id         TEXT PRIMARY KEY,
                    run_id     TEXT NOT NULL REFERENCES runs(id),
                    phase      TEXT NOT NULL,
                    name       TEXT NOT NULL,
                    format     TEXT NOT NULL,
                    path       TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    schema_name TEXT DEFAULT '',
                    schema_version TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS evidences (
                    evidence_id  TEXT PRIMARY KEY,
                    run_id       TEXT NOT NULL REFERENCES runs(id),
                    complaint_id TEXT NOT NULL,
                    cluster_id   TEXT NOT NULL,
                    quote        TEXT NOT NULL,
                    reason       TEXT NOT NULL,
                    source       TEXT DEFAULT '',
                    created_at   TEXT
                );

                CREATE TABLE IF NOT EXISTS decisions (
                    id         TEXT PRIMARY KEY,
                    run_id     TEXT NOT NULL REFERENCES runs(id),
                    phase      TEXT NOT NULL,
                    decision   TEXT NOT NULL,
                    rationale  TEXT NOT NULL DEFAULT '',
                    decided_at TEXT NOT NULL,
                    decision_value TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS events (
                    id         TEXT PRIMARY KEY,
                    run_id     TEXT NOT NULL REFERENCES runs(id),
                    phase      TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload    TEXT NOT NULL DEFAULT '{}',
                    occurred_at TEXT NOT NULL,
                    level      TEXT DEFAULT 'info',
                    message    TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS run_reviews (
                    id             TEXT PRIMARY KEY,
                    run_id         TEXT NOT NULL REFERENCES runs(id),
                    review_type    TEXT NOT NULL DEFAULT 'note',
                    status         TEXT NOT NULL DEFAULT 'open',
                    summary        TEXT NOT NULL,
                    detail         TEXT NOT NULL DEFAULT '',
                    author         TEXT NOT NULL DEFAULT '',
                    phase_name     TEXT DEFAULT '',
                    artifact_name  TEXT DEFAULT '',
                    artifact_format TEXT DEFAULT '',
                    created_at     TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS run_attempts (
                    id               TEXT PRIMARY KEY,
                    run_id           TEXT NOT NULL REFERENCES runs(id),
                    attempt_number   INTEGER NOT NULL,
                    status           TEXT NOT NULL,
                    trigger          TEXT NOT NULL DEFAULT 'manual',
                    requested_phase  TEXT DEFAULT '',
                    worker_id        TEXT DEFAULT '',
                    created_at       TEXT NOT NULL,
                    started_at       TEXT,
                    heartbeat_at     TEXT,
                    finished_at      TEXT,
                    lease_expires_at TEXT,
                    error_code       TEXT,
                    error_message    TEXT,
                    metadata         TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(run_id, attempt_number)
                );

                CREATE TABLE IF NOT EXISTS queue_entries (
                    id           TEXT PRIMARY KEY,
                    run_id       TEXT NOT NULL REFERENCES runs(id),
                    attempt_id   TEXT NOT NULL REFERENCES run_attempts(id),
                    status       TEXT NOT NULL DEFAULT 'queued',
                    priority     INTEGER NOT NULL DEFAULT 100,
                    available_at TEXT NOT NULL,
                    claimed_at   TEXT,
                    worker_id    TEXT DEFAULT '',
                    created_at   TEXT NOT NULL,
                    updated_at   TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS worker_leases (
                    worker_id        TEXT PRIMARY KEY,
                    status           TEXT NOT NULL DEFAULT 'idle',
                    run_id           TEXT DEFAULT '',
                    attempt_id       TEXT DEFAULT '',
                    heartbeat_at     TEXT NOT NULL,
                    lease_expires_at TEXT NOT NULL,
                    metadata         TEXT NOT NULL DEFAULT '{}',
                    created_at       TEXT NOT NULL,
                    updated_at       TEXT NOT NULL
                );
            """)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    # ------------------------------------------------------------------
    # Run Attempts / Queue / Worker Leases
    # ------------------------------------------------------------------

    def _next_attempt_number(self, conn: sqlite3.Connection, run_id: str) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(attempt_number), 0) AS max_attempt FROM run_attempts WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return int(row["max_attempt"]) + 1

    def _deserialize_run_attempt(self, row: sqlite3.Row) -> RunAttemptRecord:
        return RunAttemptRecord(
            id=row["id"],
            run_id=row["run_id"],
            attempt_number=int(row["attempt_number"]),
            status=row["status"],
            trigger=row["trigger"],
            requested_phase=row["requested_phase"] or None,
            worker_id=row["worker_id"] or None,
            created_at=row["created_at"],
            started_at=row["started_at"],
            heartbeat_at=row["heartbeat_at"],
            finished_at=row["finished_at"],
            lease_expires_at=row["lease_expires_at"],
            error_code=row["error_code"],
            error_message=row["error_message"],
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
        )

    def _deserialize_queue_entry(self, row: sqlite3.Row) -> QueueEntryRecord:
        return QueueEntryRecord(
            id=row["id"],
            run_id=row["run_id"],
            attempt_id=row["attempt_id"],
            status=row["status"],
            priority=int(row["priority"]),
            available_at=row["available_at"],
            claimed_at=row["claimed_at"],
            worker_id=row["worker_id"] or None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _deserialize_worker_lease(self, row: sqlite3.Row) -> WorkerLeaseRecord:
        return WorkerLeaseRecord(
            worker_id=row["worker_id"],
            status=row["status"],
            run_id=row["run_id"] or None,
            attempt_id=row["attempt_id"] or None,
            heartbeat_at=row["heartbeat_at"],
            lease_expires_at=row["lease_expires_at"],
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _deserialize_review(self, row: sqlite3.Row) -> ReviewRecord:
        return ReviewRecord(
            id=row["id"],
            run_id=row["run_id"],
            review_type=row["review_type"],
            status=row["status"],
            summary=row["summary"],
            detail=row["detail"],
            author=row["author"],
            phase_name=row["phase_name"] or None,
            artifact_name=row["artifact_name"] or None,
            artifact_format=row["artifact_format"] or None,
            created_at=row["created_at"],
        )

    def _upsert_worker_lease_in_conn(
        self,
        conn: sqlite3.Connection,
        *,
        worker_id: str,
        status: str,
        lease_expires_at: str,
        run_id: str | None = None,
        attempt_id: str | None = None,
        metadata: dict | None = None,
        now: str | None = None,
    ) -> None:
        effective_now = now or self._now()
        conn.execute(
            """
            INSERT INTO worker_leases (
                worker_id, status, run_id, attempt_id, heartbeat_at, lease_expires_at,
                metadata, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(worker_id) DO UPDATE SET
                status = excluded.status,
                run_id = excluded.run_id,
                attempt_id = excluded.attempt_id,
                heartbeat_at = excluded.heartbeat_at,
                lease_expires_at = excluded.lease_expires_at,
                metadata = excluded.metadata,
                updated_at = excluded.updated_at
            """,
            (
                worker_id,
                status,
                run_id or "",
                attempt_id or "",
                effective_now,
                lease_expires_at,
                json.dumps(metadata or {}),
                effective_now,
                effective_now,
            ),
        )

    @staticmethod
    def _assert_attempt_is_mutable(current: RunAttemptRecord, worker_id: str) -> None:
        if current.status in {"completed", "failed", "cancelled"}:
            raise ValueError(f"attempt is already terminal: {current.id}")
        if current.worker_id and current.worker_id != worker_id:
            raise ValueError(f"attempt {current.id} is owned by worker {current.worker_id}")

    def get_run_attempt(self, attempt_id: str) -> RunAttemptRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM run_attempts WHERE id = ?", (attempt_id,)).fetchone()
            return self._deserialize_run_attempt(row) if row is not None else None

    def list_run_attempts(self, run_id: str) -> list[RunAttemptRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM run_attempts WHERE run_id = ? ORDER BY attempt_number",
                (run_id,),
            ).fetchall()
            return [self._deserialize_run_attempt(row) for row in rows]

    def list_recoverable_attempts(self, as_of: str | None = None) -> list[RunAttemptRecord]:
        effective_as_of = as_of or self._now()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM run_attempts
                WHERE status IN ('running', 'recovering')
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= ?
                ORDER BY lease_expires_at ASC, created_at ASC
                """,
                (effective_as_of,),
            ).fetchall()
            return [self._deserialize_run_attempt(row) for row in rows]

    def get_latest_run_attempt(self, run_id: str) -> RunAttemptRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM run_attempts WHERE run_id = ? ORDER BY attempt_number DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            return self._deserialize_run_attempt(row) if row is not None else None

    def create_run_attempt(
        self,
        run_id: str,
        *,
        status: str = "queued",
        trigger: str = "manual",
        requested_phase: str | None = None,
        metadata: dict | None = None,
    ) -> RunAttemptRecord:
        now = self._now()
        attempt_id = f"att_{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            attempt_number = self._next_attempt_number(conn, run_id)
            conn.execute(
                """
                INSERT INTO run_attempts (
                    id, run_id, attempt_number, status, trigger, requested_phase,
                    worker_id, created_at, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?)
                """,
                (
                    attempt_id,
                    run_id,
                    attempt_number,
                    status,
                    trigger,
                    requested_phase or "",
                    now,
                    json.dumps(metadata or {}),
                ),
            )
        return self.get_run_attempt(attempt_id)  # type: ignore[return-value]

    def update_run_attempt(
        self,
        attempt_id: str,
        *,
        status: str,
        worker_id: str | None = None,
        heartbeat_at: str | None = None,
        lease_expires_at: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        metadata: dict | None = None,
    ) -> RunAttemptRecord | None:
        current = self.get_run_attempt(attempt_id)
        if current is None:
            return None
        now = self._now()
        effective_heartbeat = heartbeat_at or now
        started_at = current.started_at or (now if status in {"running", "recovering"} else None)
        finished_at = now if status in {"completed", "failed", "cancelled"} else None
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_attempts
                SET status = ?, worker_id = ?, started_at = ?, heartbeat_at = ?,
                    finished_at = ?, lease_expires_at = ?, error_code = ?, error_message = ?, metadata = ?
                WHERE id = ?
                """,
                (
                    status,
                    worker_id or current.worker_id or "",
                    started_at,
                    effective_heartbeat,
                    finished_at,
                    lease_expires_at,
                    error_code,
                    error_message,
                    json.dumps(metadata if metadata is not None else current.metadata),
                    attempt_id,
                ),
            )
        return self.get_run_attempt(attempt_id)

    def enqueue_run(
        self,
        run_id: str,
        *,
        trigger: str = "manual",
        requested_phase: str | None = None,
        priority: int = 100,
        metadata: dict | None = None,
        available_at: str | None = None,
    ) -> tuple[RunAttemptRecord, QueueEntryRecord]:
        run = self.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        attempt_metadata = dict(metadata or {})
        effective_phase, template_reconciliation = normalize_requested_phase_for_template(
            run.constraints,
            requested_phase,
            fallback_phase=run.current_phase,
        )
        if template_reconciliation is not None:
            attempt_metadata["template_reconciliation"] = template_reconciliation
        attempt = self.create_run_attempt(
            run_id,
            status="queued",
            trigger=trigger,
            requested_phase=effective_phase,
            metadata=attempt_metadata,
        )
        now = self._now()
        queue_id = f"q_{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO queue_entries (
                    id, run_id, attempt_id, status, priority, available_at,
                    claimed_at, worker_id, created_at, updated_at
                ) VALUES (?, ?, ?, 'queued', ?, ?, NULL, '', ?, ?)
                """,
                (
                    queue_id,
                    run_id,
                    attempt.id,
                    priority,
                    available_at or now,
                    now,
                    now,
                ),
            )
        queue_entry = self.get_queue_entry(queue_id)
        self.transition_run(
            run_id,
            status="queued",
            current_phase=effective_phase or run.current_phase,
            message=f"Run enqueued for {effective_phase or run.current_phase}.",
        )
        return attempt, queue_entry  # type: ignore[return-value]

    def get_queue_entry(self, queue_entry_id: str) -> QueueEntryRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM queue_entries WHERE id = ?", (queue_entry_id,)).fetchone()
            return self._deserialize_queue_entry(row) if row is not None else None

    def get_queue_entry_for_attempt(self, attempt_id: str) -> QueueEntryRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt_id,),
            ).fetchone()
            return self._deserialize_queue_entry(row) if row is not None else None

    def list_queue_entries(self, status: str | None = None, run_id: str | None = None) -> list[QueueEntryRecord]:
        with self._connect() as conn:
            if status is None and run_id is None:
                rows = conn.execute(
                    "SELECT * FROM queue_entries ORDER BY priority ASC, available_at ASC, created_at ASC"
                ).fetchall()
            elif status is not None and run_id is None:
                rows = conn.execute(
                    """
                    SELECT * FROM queue_entries
                    WHERE status = ?
                    ORDER BY priority ASC, available_at ASC, created_at ASC
                    """,
                    (status,),
                ).fetchall()
            elif status is None and run_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM queue_entries
                    WHERE run_id = ?
                    ORDER BY priority ASC, available_at ASC, created_at ASC
                    """,
                    (run_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM queue_entries
                    WHERE status = ? AND run_id = ?
                    ORDER BY priority ASC, available_at ASC, created_at ASC
                    """,
                    (status, run_id),
                ).fetchall()
            return [self._deserialize_queue_entry(row) for row in rows]

    def claim_next_queue_entry(
        self,
        worker_id: str,
        *,
        lease_expires_at: str,
        metadata: dict | None = None,
    ) -> tuple[QueueEntryRecord, RunAttemptRecord] | None:
        now = self._now()
        queue_entry_id = ""
        attempt_id = ""
        run_id = ""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT * FROM queue_entries
                WHERE status = 'queued' AND available_at <= ?
                ORDER BY priority ASC, available_at ASC, created_at ASC
                LIMIT 1
                """,
                (now,),
            ).fetchone()
            if row is None:
                return None

            queue_entry_id = row["id"]
            attempt_id = row["attempt_id"]
            run_id = row["run_id"]
            updated = conn.execute(
                """
                UPDATE queue_entries
                SET status = 'claimed', claimed_at = ?, worker_id = ?, updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (now, worker_id, now, queue_entry_id),
            )
            if updated.rowcount != 1:
                return None

            attempt_row = conn.execute("SELECT * FROM run_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if attempt_row is None:
                raise RuntimeError(f"run attempt missing for queue entry: {queue_entry_id}")
            attempt_metadata = json.loads(attempt_row["metadata"]) if attempt_row["metadata"] else {}
            merged_metadata = attempt_metadata | (metadata or {}) | {"worker_id": worker_id}
            conn.execute(
                """
                UPDATE run_attempts
                SET status = 'running', worker_id = ?, started_at = COALESCE(started_at, ?),
                    heartbeat_at = ?, lease_expires_at = ?, error_code = NULL, error_message = NULL, metadata = ?
                WHERE id = ?
                """,
                (
                    worker_id,
                    now,
                    now,
                    lease_expires_at,
                    json.dumps(merged_metadata),
                    attempt_id,
                ),
            )
            self._upsert_worker_lease_in_conn(
                conn,
                worker_id=worker_id,
                status="running",
                run_id=run_id,
                attempt_id=attempt_id,
                lease_expires_at=lease_expires_at,
                metadata=merged_metadata,
                now=now,
            )

        queue_entry = self.get_queue_entry(queue_entry_id)
        attempt = self.get_run_attempt(attempt_id)
        run = self.get_run(run_id)
        if queue_entry is None or attempt is None or run is None:
            raise RuntimeError(f"failed to reload claimed queue entry: {queue_entry_id}")
        self.transition_run(
            run_id,
            status="running",
            current_phase=attempt.requested_phase or run.current_phase,
            message=f"Attempt {attempt.attempt_number} claimed by {worker_id}.",
        )
        return queue_entry, attempt

    def heartbeat_attempt(
        self,
        attempt_id: str,
        *,
        worker_id: str,
        lease_expires_at: str,
        metadata: dict | None = None,
    ) -> RunAttemptRecord | None:
        current = self.get_run_attempt(attempt_id)
        if current is None:
            return None
        self._assert_attempt_is_mutable(current, worker_id)
        now = self._now()
        merged_metadata = current.metadata | (metadata or {}) | {"worker_id": worker_id}
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_attempts
                SET worker_id = ?, heartbeat_at = ?, lease_expires_at = ?, metadata = ?
                WHERE id = ?
                """,
                (worker_id, now, lease_expires_at, json.dumps(merged_metadata), attempt_id),
            )
            queue_row = conn.execute(
                "SELECT id FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt_id,),
            ).fetchone()
            if queue_row is not None:
                conn.execute(
                    "UPDATE queue_entries SET worker_id = ?, updated_at = ? WHERE id = ?",
                    (worker_id, now, queue_row["id"]),
                )
            self._upsert_worker_lease_in_conn(
                conn,
                worker_id=worker_id,
                status="running",
                run_id=current.run_id,
                attempt_id=attempt_id,
                lease_expires_at=lease_expires_at,
                metadata=merged_metadata,
                now=now,
            )
        return self.get_run_attempt(attempt_id)

    def complete_attempt(
        self,
        attempt_id: str,
        *,
        worker_id: str,
        metadata: dict | None = None,
    ) -> tuple[RunAttemptRecord, QueueEntryRecord | None, WorkerLeaseRecord]:
        current = self.get_run_attempt(attempt_id)
        if current is None:
            raise KeyError(f"attempt not found: {attempt_id}")
        self._assert_attempt_is_mutable(current, worker_id)
        now = self._now()
        merged_metadata = current.metadata | (metadata or {}) | {"worker_id": worker_id}
        queue_entry_id = ""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_attempts
                SET status = 'completed', worker_id = ?, heartbeat_at = ?, finished_at = ?,
                    error_code = NULL, error_message = NULL, metadata = ?
                WHERE id = ?
                """,
                (worker_id, now, now, json.dumps(merged_metadata), attempt_id),
            )
            queue_row = conn.execute(
                "SELECT * FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt_id,),
            ).fetchone()
            if queue_row is not None:
                queue_entry_id = queue_row["id"]
                conn.execute(
                    """
                    UPDATE queue_entries
                    SET status = 'completed', worker_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (worker_id, now, queue_entry_id),
                )
            self._upsert_worker_lease_in_conn(
                conn,
                worker_id=worker_id,
                status="idle",
                lease_expires_at=now,
                metadata=(metadata or {}) | {"last_attempt_id": attempt_id},
                now=now,
            )

        attempt = self.get_run_attempt(attempt_id)
        queue_entry = self.get_queue_entry(queue_entry_id) if queue_entry_id else None
        worker_lease = self.get_worker_lease(worker_id)
        if attempt is None or worker_lease is None:
            raise RuntimeError(f"failed to reload completed attempt: {attempt_id}")
        return attempt, queue_entry, worker_lease

    def fail_attempt(
        self,
        attempt_id: str,
        *,
        worker_id: str,
        error_code: str,
        error_message: str,
        metadata: dict | None = None,
    ) -> tuple[RunAttemptRecord, QueueEntryRecord | None, WorkerLeaseRecord]:
        current = self.get_run_attempt(attempt_id)
        if current is None:
            raise KeyError(f"attempt not found: {attempt_id}")
        self._assert_attempt_is_mutable(current, worker_id)
        now = self._now()
        merged_metadata = current.metadata | (metadata or {}) | {"worker_id": worker_id, "last_error_code": error_code}
        queue_entry_id = ""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_attempts
                SET status = 'failed', worker_id = ?, heartbeat_at = ?, finished_at = ?,
                    error_code = ?, error_message = ?, metadata = ?
                WHERE id = ?
                """,
                (worker_id, now, now, error_code, error_message, json.dumps(merged_metadata), attempt_id),
            )
            queue_row = conn.execute(
                "SELECT * FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt_id,),
            ).fetchone()
            if queue_row is not None:
                queue_entry_id = queue_row["id"]
                conn.execute(
                    """
                    UPDATE queue_entries
                    SET status = 'failed', worker_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (worker_id, now, queue_entry_id),
                )
            self._upsert_worker_lease_in_conn(
                conn,
                worker_id=worker_id,
                status="idle",
                lease_expires_at=now,
                metadata=(metadata or {}) | {"last_attempt_id": attempt_id, "last_error_code": error_code},
                now=now,
            )

        attempt = self.get_run_attempt(attempt_id)
        queue_entry = self.get_queue_entry(queue_entry_id) if queue_entry_id else None
        worker_lease = self.get_worker_lease(worker_id)
        if attempt is None or worker_lease is None:
            raise RuntimeError(f"failed to reload failed attempt: {attempt_id}")
        run = self.get_run(attempt.run_id)
        if run is None:
            raise RuntimeError(f"run missing for failed attempt: {attempt.run_id}")
        self.transition_run(
            attempt.run_id,
            status="failed",
            current_phase=attempt.requested_phase or run.current_phase,
            message=f"Attempt {attempt.attempt_number} failed.",
            error_code=error_code,
            error_message=error_message,
        )
        return attempt, queue_entry, worker_lease

    def recover_stale_attempt(
        self,
        attempt_id: str,
        *,
        recovery_reason: str = "lease_expired",
    ) -> tuple[RunAttemptRecord, QueueEntryRecord | None, WorkerLeaseRecord | None]:
        current = self.get_run_attempt(attempt_id)
        if current is None:
            raise KeyError(f"attempt not found: {attempt_id}")
        if current.status not in {"running", "recovering"}:
            raise ValueError(f"attempt is not recoverable: {attempt_id}")
        if not current.lease_expires_at:
            raise ValueError(f"attempt has no lease to recover: {attempt_id}")

        now = self._now()
        previous_worker_id = current.worker_id or ""
        queue_entry_id = ""
        with self._connect() as conn:
            merged_metadata = current.metadata | {
                "recovery_reason": recovery_reason,
                "recovered_at": now,
                "previous_worker_id": previous_worker_id,
            }
            conn.execute(
                """
                UPDATE run_attempts
                SET status = 'recovering', worker_id = '', heartbeat_at = ?, lease_expires_at = NULL,
                    metadata = ?
                WHERE id = ?
                """,
                (now, json.dumps(merged_metadata), attempt_id),
            )
            queue_row = conn.execute(
                "SELECT * FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt_id,),
            ).fetchone()
            if queue_row is not None:
                queue_entry_id = queue_row["id"]
                conn.execute(
                    """
                    UPDATE queue_entries
                    SET status = 'queued', claimed_at = NULL, worker_id = '', available_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, queue_entry_id),
                )
            if previous_worker_id:
                self._upsert_worker_lease_in_conn(
                    conn,
                    worker_id=previous_worker_id,
                    status="expired",
                    lease_expires_at=now,
                    metadata={
                        "last_attempt_id": attempt_id,
                        "recovery_reason": recovery_reason,
                    },
                    now=now,
                )

        attempt = self.get_run_attempt(attempt_id)
        queue_entry = self.get_queue_entry(queue_entry_id) if queue_entry_id else None
        worker_lease = self.get_worker_lease(previous_worker_id) if previous_worker_id else None
        if attempt is None:
            raise RuntimeError(f"failed to reload recovered attempt: {attempt_id}")
        run = self.get_run(attempt.run_id)
        if run is None:
            raise RuntimeError(f"run missing for recovered attempt: {attempt.run_id}")
        self.transition_run(
            attempt.run_id,
            status="queued",
            current_phase=attempt.requested_phase or run.current_phase,
            message=f"Attempt {attempt.attempt_number} recovered after stale lease.",
        )
        return attempt, queue_entry, worker_lease

    def cancel_attempt(
        self,
        run_id: str,
        *,
        attempt_id: str | None = None,
        cancelled_by: str = "api",
        reason: str | None = None,
    ) -> tuple[RunAttemptRecord, QueueEntryRecord | None, WorkerLeaseRecord | None]:
        run = self.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        attempt = self.get_run_attempt(attempt_id) if attempt_id else self.get_latest_run_attempt(run_id)
        if attempt is None or attempt.run_id != run_id:
            raise ValueError("attempt not found for run")
        if attempt.status in {"completed", "failed", "cancelled"}:
            raise ValueError(f"attempt is already terminal: {attempt.id}")

        now = self._now()
        effective_reason = reason or "cancelled by operator"
        merged_metadata = attempt.metadata | {
            "cancelled_by": cancelled_by,
            "cancellation_reason": effective_reason,
            "cancelled_at": now,
        }
        queue_entry_id = ""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_attempts
                SET status = 'cancelled', worker_id = ?, heartbeat_at = ?, finished_at = ?,
                    error_code = ?, error_message = ?, metadata = ?
                WHERE id = ?
                """,
                (
                    attempt.worker_id or "",
                    now,
                    now,
                    "cancelled",
                    effective_reason,
                    json.dumps(merged_metadata),
                    attempt.id,
                ),
            )
            queue_row = conn.execute(
                "SELECT * FROM queue_entries WHERE attempt_id = ? ORDER BY created_at DESC LIMIT 1",
                (attempt.id,),
            ).fetchone()
            if queue_row is not None:
                queue_entry_id = queue_row["id"]
                conn.execute(
                    """
                    UPDATE queue_entries
                    SET status = 'cancelled', updated_at = ?, worker_id = ?
                    WHERE id = ?
                    """,
                    (now, attempt.worker_id or "", queue_entry_id),
                )
            if attempt.worker_id:
                self._upsert_worker_lease_in_conn(
                    conn,
                    worker_id=attempt.worker_id,
                    status="idle",
                    lease_expires_at=now,
                    metadata={"last_attempt_id": attempt.id, "cancellation_reason": effective_reason},
                    now=now,
                )

        cancelled_attempt = self.get_run_attempt(attempt.id)
        queue_entry = self.get_queue_entry(queue_entry_id) if queue_entry_id else None
        worker_lease = self.get_worker_lease(attempt.worker_id) if attempt.worker_id else None
        if cancelled_attempt is None:
            raise RuntimeError(f"failed to reload cancelled attempt: {attempt.id}")
        self.transition_run(
            run_id,
            status="cancelled",
            current_phase=cancelled_attempt.requested_phase or run.current_phase,
            message=f"Attempt {cancelled_attempt.attempt_number} cancelled.",
        )
        return cancelled_attempt, queue_entry, worker_lease

    def retry_run(
        self,
        run_id: str,
        *,
        attempt_id: str | None = None,
        requested_phase: str | None = None,
        priority: int = 100,
        metadata: dict | None = None,
    ) -> tuple[RunAttemptRecord, QueueEntryRecord]:
        run = self.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")

        source_attempt = self.get_run_attempt(attempt_id) if attempt_id else self.get_latest_run_attempt(run_id)
        if source_attempt is None or source_attempt.run_id != run_id:
            raise ValueError("no attempts available to retry")
        if source_attempt.status not in {"failed", "cancelled", "completed"}:
            raise ValueError(f"cannot retry non-terminal attempt: {source_attempt.id}")

        retry_metadata = dict(metadata or {})
        retry_metadata.update(
            {
                "retry_from_attempt_id": source_attempt.id,
                "retry_from_attempt_number": source_attempt.attempt_number,
                "retry_from_status": source_attempt.status,
            }
        )
        return self.enqueue_run(
            run_id,
            trigger="retry",
            requested_phase=requested_phase or source_attempt.requested_phase or run.current_phase,
            priority=priority,
            metadata=retry_metadata,
        )

    def upsert_worker_lease(
        self,
        worker_id: str,
        *,
        status: str,
        run_id: str | None = None,
        attempt_id: str | None = None,
        lease_expires_at: str,
        metadata: dict | None = None,
    ) -> WorkerLeaseRecord:
        now = self._now()
        with self._connect() as conn:
            self._upsert_worker_lease_in_conn(
                conn,
                worker_id=worker_id,
                status=status,
                run_id=run_id,
                attempt_id=attempt_id,
                lease_expires_at=lease_expires_at,
                metadata=metadata,
                now=now,
            )
        return self.get_worker_lease(worker_id)  # type: ignore[return-value]

    def get_worker_lease(self, worker_id: str) -> WorkerLeaseRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM worker_leases WHERE worker_id = ?", (worker_id,)).fetchone()
            return self._deserialize_worker_lease(row) if row is not None else None

    def list_worker_leases(self) -> list[WorkerLeaseRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM worker_leases ORDER BY worker_id").fetchall()
            return [self._deserialize_worker_lease(row) for row in rows]

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def create_run(self, keyword: str, constraints: dict | None = None) -> RunRecord:
        run_id = "run_" + uuid.uuid4().hex[:12]
        now = self._now()
        constraints = constraints or {}
        constraints_column = self._column_name("runs", "constraints", "constraints_json")
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO runs (id, keyword, {constraints_column}, status, current_phase, created_at, updated_at) "
                "VALUES (?, ?, ?, 'pending', 'P01', ?, ?)",
                (run_id, keyword, json.dumps(constraints), now, now),
            )
            for phase in PHASES:
                conn.execute(
                    "INSERT INTO phases (run_id, phase, status, summary) VALUES (?, ?, 'pending', '')",
                    (run_id, phase),
                )
        return self.get_run(run_id)  # type: ignore[return-value]

    def transition_run(
        self,
        run_id: str,
        status: str,
        current_phase: str,
        message: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Transition a run to a new status and phase."""
        now = self._now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET status = ?, current_phase = ?, updated_at = ?, last_error_code = ?, last_error_message = ? WHERE id = ?",
                (
                    status,
                    current_phase,
                    now,
                    error_code if status == "failed" else None,
                    error_message if status == "failed" else None,
                    run_id,
                ),
            )
            # Add an event for this transition
            if message:
                event_id = f"evt_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    "INSERT INTO events (id, run_id, phase, event_type, payload, occurred_at, level, message) VALUES (?, ?, ?, 'transition', ?, ?, ?, ?)",
                    (
                        event_id,
                        run_id,
                        current_phase,
                        json.dumps(
                            {
                                "message": message,
                                "error_code": error_code,
                                "error_message": error_message,
                            }
                        ),
                        now,
                        "error" if status == "failed" else "info",
                        message,
                    ),
                )

    def get_run(self, run_id: str) -> RunRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._deserialize_run(row) if row is not None else None

    def _deserialize_run(self, row: sqlite3.Row) -> RunRecord:
        constraints_json = row.get("constraints", row.get("constraints_json", "{}"))
        return RunRecord(
            id=row["id"],
            keyword=row["keyword"],
            constraints=json.loads(constraints_json),
            status=row["status"],
            current_phase=row["current_phase"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_error_code=row.get("last_error_code"),
            last_error_message=row.get("last_error_message"),
        )

    @staticmethod
    def _template_id_for_run(run: RunRecord) -> str:
        return extract_template_id(run.constraints)

    def list_runs(
        self,
        *,
        keyword: str | None = None,
        status: str | None = None,
        current_phase: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None,
        updated_after: str | None = None,
        updated_before: str | None = None,
        template_id: str | None = None,
        limit: int | None = None,
    ) -> list[RunRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()
            runs = [self._deserialize_run(row) for row in rows]

        filtered: list[RunRecord] = []
        keyword_filter = keyword.strip().lower() if keyword else None
        template_filter = template_id.strip() if template_id else None
        for run in runs:
            if keyword_filter and keyword_filter not in run.keyword.lower():
                continue
            if status and run.status != status:
                continue
            if current_phase and run.current_phase != current_phase:
                continue
            if created_after and run.created_at < created_after:
                continue
            if created_before and run.created_at > created_before:
                continue
            if updated_after and run.updated_at < updated_after:
                continue
            if updated_before and run.updated_at > updated_before:
                continue
            if template_filter and self._template_id_for_run(run) != template_filter:
                continue
            filtered.append(run)

        if limit is not None:
            return filtered[:limit]
        return filtered

    def update_run_constraints(self, run_id: str, constraints: dict) -> RunRecord | None:
        now = self._now()
        constraints_column = self._column_name("runs", "constraints", "constraints_json")
        with self._connect() as conn:
            updated = conn.execute(
                f"UPDATE runs SET {constraints_column} = ?, updated_at = ? WHERE id = ?",
                (json.dumps(constraints), now, run_id),
            )
            if updated.rowcount != 1:
                return None
        return self.get_run(run_id)

    def update_run_automation_settings(
        self,
        run_id: str,
        *,
        execution_mode: str,
        required_approval_phases: list[str] | None = None,
        guardrails: dict | None = None,
        updated_by: str = "api",
    ) -> RunRecord | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        constraints = build_automation_constraints(
            run.constraints,
            execution_mode=execution_mode,
            required_approval_phases=required_approval_phases,
            guardrails=guardrails,
            updated_by=updated_by,
            updated_at=self._now(),
        )
        return self.update_run_constraints(run_id, constraints)

    def update_run_template_selection(
        self,
        run_id: str,
        *,
        template_id: str,
        updated_by: str = "api",
    ) -> RunRecord | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        previous_template_id = self._template_id_for_run(run)
        updated_at = self._now()
        constraints = dict(run.constraints)
        constraints["template_id"] = template_id
        constraints.pop("template", None)
        template_history = constraints.get("template_history")
        history_items = template_history if isinstance(template_history, list) else []
        history_items = [
            item for item in history_items
            if isinstance(item, dict)
        ]
        history_items.append(
            {
                "previous_template_id": previous_template_id,
                "template_id": template_id,
                "updated_by": updated_by,
                "updated_at": updated_at,
            }
        )
        constraints["template_history"] = history_items[-10:]
        constraints["template_reconciliation"] = {
            "status": "pending",
            "reason": "template_selection_changed",
            "required_phase": TEMPLATE_RECONCILIATION_REQUIRED_PHASE,
            "resume_from_phase": TEMPLATE_RECONCILIATION_BASE_PHASE,
            "previous_template_id": previous_template_id,
            "template_id": template_id,
            "updated_by": updated_by,
            "updated_at": updated_at,
        }
        updated_run = self.update_run_constraints(run_id, constraints)
        if updated_run is None:
            return None
        if phase_at_or_after(run.current_phase, TEMPLATE_RECONCILIATION_REQUIRED_PHASE):
            self._reset_phase_states_from(
                run_id,
                TEMPLATE_RECONCILIATION_REQUIRED_PHASE,
                detail={
                    "reason": "template_selection_changed",
                    "template_id": template_id,
                    "previous_template_id": previous_template_id,
                    "updated_by": updated_by,
                    "updated_at": updated_at,
                },
            )
            self.transition_run(
                run_id,
                status="pending",
                current_phase=TEMPLATE_RECONCILIATION_BASE_PHASE,
                message=f"Template selection updated to {template_id}; rerun from {TEMPLATE_RECONCILIATION_REQUIRED_PHASE} required.",
            )
        return self.get_run(run_id)

    def create_run_review(
        self,
        run_id: str,
        *,
        review_type: str,
        status: str,
        summary: str,
        detail: str = "",
        author: str = "",
        phase_name: str | None = None,
        artifact_name: str | None = None,
        artifact_format: str | None = None,
    ) -> ReviewRecord:
        run = self.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        review_id = f"rev_{uuid.uuid4().hex[:12]}"
        created_at = self._now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO run_reviews (
                    id, run_id, review_type, status, summary, detail, author,
                    phase_name, artifact_name, artifact_format, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    run_id,
                    review_type,
                    status,
                    summary,
                    detail,
                    author,
                    phase_name or "",
                    artifact_name or "",
                    artifact_format or "",
                    created_at,
                ),
            )
        review = self.get_run_review(review_id)
        if review is None:
            raise RuntimeError(f"failed to reload created review: {review_id}")
        return review

    def get_run_review(self, review_id: str) -> ReviewRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM run_reviews WHERE id = ?", (review_id,)).fetchone()
        return self._deserialize_review(row) if row is not None else None

    def list_run_reviews(self, run_id: str) -> list[ReviewRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM run_reviews WHERE run_id = ? ORDER BY created_at ASC, id ASC",
                (run_id,),
            ).fetchall()
        return [self._deserialize_review(row) for row in rows]

    def mark_template_reconciliation_completed(
        self,
        run_id: str,
        *,
        completed_phase: str,
        completed_by: str,
    ) -> RunRecord | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        constraints = dict(run.constraints)
        reconciliation = constraints.get("template_reconciliation")
        if not isinstance(reconciliation, dict):
            return run
        if str(reconciliation.get("status", "")) == "completed":
            return run
        updated = dict(reconciliation)
        updated["status"] = "completed"
        updated["completed_phase"] = completed_phase
        updated["completed_by"] = completed_by
        updated["completed_at"] = self._now()
        constraints["template_reconciliation"] = updated
        return self.update_run_constraints(run_id, constraints)

    def _reset_phase_states_from(
        self,
        run_id: str,
        from_phase: str,
        *,
        detail: dict[str, Any] | None = None,
    ) -> None:
        summary = json.dumps(detail or {})
        now = self._now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE phases
                SET status = 'pending', summary = ?, started_at = NULL, finished_at = NULL
                WHERE run_id = ? AND phase IN (?, ?, ?)
                """,
                (
                    summary,
                    run_id,
                    from_phase,
                    "P06",
                    "P07",
                ),
            )

    # ------------------------------------------------------------------
    # Phases
    # ------------------------------------------------------------------

    def get_phases(self, run_id: str) -> list[PhaseState]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM phases WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
            return [
                PhaseState(
                    phase_name=r["phase"],
                    status=r["status"],
                    detail=json.loads(r["summary"]) if r["summary"] else {},
                    started_at=r["started_at"],
                    finished_at=r["finished_at"],
                )
                for r in rows
            ]

    def set_phase_status(
        self,
        run_id: str,
        phase_name: str,
        status: str,
        detail: dict | None = None,
    ) -> None:
        """Update the status of a phase."""
        now = self._now()
        detail_json = json.dumps(detail) if detail else ""
        with self._connect() as conn:
            conn.execute(
                "UPDATE phases SET status = ?, summary = ?, finished_at = ? WHERE run_id = ? AND phase = ?",
                (status, detail_json, now if status in ("completed", "failed") else None, run_id, phase_name),
            )
            # Update run status and current_phase
            if status == "running":
                conn.execute(
                    "UPDATE runs SET status = 'running', current_phase = ?, updated_at = ? WHERE id = ?",
                    (phase_name, now, run_id),
                )
            elif status == "completed":
                # Find next phase
                phase_idx = PHASES.index(phase_name) if phase_name in PHASES else -1
                if phase_idx + 1 < len(PHASES):
                    next_phase = PHASES[phase_idx + 1]
                    conn.execute(
                        "UPDATE runs SET current_phase = ?, updated_at = ? WHERE id = ?",
                        (next_phase, now, run_id),
                    )
                else:
                    conn.execute(
                        "UPDATE runs SET status = 'completed', updated_at = ? WHERE id = ?",
                        (now, run_id),
                    )

    # ------------------------------------------------------------------
    # Evidences
    # ------------------------------------------------------------------

    def add_evidence(
        self,
        run_id: str,
        complaint_id: str,
        cluster_id: str,
        quote: str,
        reason: str,
        source: str,
    ) -> EvidenceRecord:
        """Add an evidence record."""
        evidence_id = f"ev_{uuid.uuid4().hex[:12]}"
        now = self._now()
        id_column = self._column_name("evidences", "evidence_id", "id")
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO evidences ({id_column}, run_id, complaint_id, cluster_id, quote, reason, source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (evidence_id, run_id, complaint_id, cluster_id, quote, reason, source, now),
            )
        return EvidenceRecord(
            id=evidence_id,
            run_id=run_id,
            complaint_id=complaint_id,
            cluster_id=cluster_id,
            quote=quote,
            reason=reason,
            source=source,
            created_at=now,
        )

    # ------------------------------------------------------------------
    # Artifacts
    # ------------------------------------------------------------------

    def add_artifact(
        self,
        run_id: str,
        phase_name: str,
        artifact_name: str,
        format: str,
        path: str,
        schema_name: str = "",
        schema_version: str = "",
    ) -> ArtifactRecord:
        """Add an artifact record."""
        artifact_id = f"art_{uuid.uuid4().hex[:12]}"
        now = self._now()
        phase_column = self._column_name("artifacts", "phase", "phase_name")
        name_column = self._column_name("artifacts", "name", "artifact_name")
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO artifacts (id, run_id, {phase_column}, {name_column}, format, path, created_at, schema_name, schema_version) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (artifact_id, run_id, phase_name, artifact_name, format, path, now, schema_name, schema_version),
            )
        return ArtifactRecord(
            id=artifact_id,
            run_id=run_id,
            phase_name=phase_name,
            artifact_name=artifact_name,
            format=format,
            schema_name=schema_name,
            schema_version=schema_version,
            path=path,
            created_at=now,
        )

    def save_artifact(
        self,
        run_id: str,
        phase_name: str,
        artifact_name: str,
        format_name: str,
        content: str | dict | list,
        schema_name: str = "",
        schema_version: str = "",
    ) -> ArtifactRecord:
        """Save an artifact to disk and record it in the database."""
        artifact_dir = self.root / "data" / "runs" / run_id / "artifacts" / phase_name
        artifact_dir.mkdir(parents=True, exist_ok=True)

        ext = "json" if format_name == "json" else "md"
        artifact_path = artifact_dir / f"{artifact_name}.{ext}"

        # Write content to file
        if isinstance(content, (dict, list)):
            import json

            artifact_path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
        else:
            artifact_path.write_text(content, encoding="utf-8")

        # Add artifact record
        return self.add_artifact(
            run_id=run_id,
            phase_name=phase_name,
            artifact_name=artifact_name,
            format=format_name,
            path=str(artifact_path),
            schema_name=schema_name,
            schema_version=schema_version,
        )

    # ------------------------------------------------------------------
    # Artifacts
    # ------------------------------------------------------------------

    def list_artifacts(self, run_id: str) -> list[ArtifactRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at", (run_id,)
            ).fetchall()
            return [
                ArtifactRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    phase_name=r.get("phase", r.get("phase_name", "")),
                    artifact_name=r.get("name", r.get("artifact_name", "")),
                    format=r["format"],
                    path=r["path"],
                    created_at=r["created_at"],
                    schema_name=r.get("schema_name", ""),
                    schema_version=r.get("schema_version", ""),
                )
                for r in rows
            ]

    def read_artifact_content(self, artifact: ArtifactRecord) -> Any:
        artifact_path = Path(artifact.path)
        if not artifact_path.is_absolute():
            artifact_path = self.root / artifact_path
        if not artifact_path.exists():
            return None

        raw = artifact_path.read_text(encoding="utf-8")
        if artifact.format == "json":
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw
        return raw

    def list_artifact_contents(self, run_id: str, format_name: str | None = None) -> list[dict[str, Any]]:
        artifacts = self.list_artifacts(run_id)
        if format_name:
            artifacts = [artifact for artifact in artifacts if artifact.format == format_name]
        return [
            {
                "artifact": artifact.to_dict(),
                "content": self.read_artifact_content(artifact),
            }
            for artifact in artifacts
        ]

    # ------------------------------------------------------------------
    # Decisions
    # ------------------------------------------------------------------

    def add_decision(
        self,
        run_id: str,
        phase_name: str,
        decision_key: str,
        decision_value: str,
        rationale: str = "",
    ) -> DecisionRecord:
        decision_id = f"dec_{uuid.uuid4().hex[:12]}"
        now = self._now()
        phase_column = self._column_name("decisions", "phase", "phase_name")
        decision_column = self._column_name("decisions", "decision", "decision_key")
        created_at_column = self._column_name("decisions", "decided_at", "created_at")
        with self._connect() as conn:
            conn.execute(
                f"INSERT INTO decisions (id, run_id, {phase_column}, {decision_column}, rationale, {created_at_column}, decision_value) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (decision_id, run_id, phase_name, decision_key, rationale, now, decision_value),
            )
        return DecisionRecord(
            id=decision_id,
            run_id=run_id,
            phase_name=phase_name,
            decision_key=decision_key,
            decision_value=decision_value,
            rationale=rationale,
            created_at=now,
        )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def append_event(
        self,
        run_id: str,
        level: str,
        event_type: str,
        message: str,
        detail: dict | None = None,
    ) -> EventRecord:
        """Append an event to the run."""
        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        now = self._now()
        detail_json = json.dumps(detail) if detail else "{}"
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO events (id, run_id, phase, event_type, payload, occurred_at, level, message) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (event_id, run_id, "", event_type, detail_json, now, level, message),
            )
        return EventRecord(
            id=event_id,
            run_id=run_id,
            level=level,
            event_type=event_type,
            message=message,
            detail=detail or {},
            created_at=now,
        )

    # ------------------------------------------------------------------
    # Full run view
    # ------------------------------------------------------------------

    def get_run_view(self, run_id: str) -> RunView | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        with self._connect() as conn:
            phase_rows = conn.execute(
                "SELECT * FROM phases WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
            artifact_rows = conn.execute(
                "SELECT * FROM artifacts WHERE run_id = ?", (run_id,)
            ).fetchall()
            evidence_rows = conn.execute(
                "SELECT * FROM evidences WHERE run_id = ?", (run_id,)
            ).fetchall()
            decision_rows = conn.execute(
                "SELECT * FROM decisions WHERE run_id = ?", (run_id,)
            ).fetchall()
            event_rows = conn.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
            review_rows = conn.execute(
                "SELECT * FROM run_reviews WHERE run_id = ? ORDER BY created_at, id", (run_id,)
            ).fetchall()

        return RunView(
            run=run,
            phases=[
                PhaseState(
                    phase_name=r["phase"],
                    status=r["status"],
                    detail=json.loads(r["summary"]) if r["summary"] else {},
                    started_at=r["started_at"],
                    finished_at=r["finished_at"],
                )
                for r in phase_rows
            ],
            artifacts=[
                ArtifactRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    phase_name=r.get("phase", r.get("phase_name", "")),
                    artifact_name=r.get("name", r.get("artifact_name", "")),
                    format=r["format"],
                    schema_name=r.get("schema_name", ""),
                    schema_version=r.get("schema_version", ""),
                    path=r["path"],
                    created_at=r["created_at"],
                )
                for r in artifact_rows
            ],
            evidences=[
                EvidenceRecord(
                    id=r.get("evidence_id", r.get("id", "")),
                    run_id=r["run_id"],
                    complaint_id=r["complaint_id"],
                    cluster_id=r["cluster_id"],
                    quote=r["quote"],
                    reason=r["reason"],
                    source=r.get("source", ""),
                    created_at=r.get("created_at", ""),
                )
                for r in evidence_rows
            ],
            decisions=[
                DecisionRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    phase_name=r.get("phase", r.get("phase_name", "")),
                    decision_key=r.get("decision", r.get("decision_key", "")),
                    decision_value=r.get("decision_value", ""),
                    rationale=r["rationale"],
                    created_at=r.get("decided_at", r.get("created_at", "")),
                )
                for r in decision_rows
            ],
            events=[
                EventRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    level=r.get("level", "info"),
                    event_type=r["event_type"],
                    message=r.get("message", ""),
                    detail=json.loads(r["payload"]) if r.get("payload") else {},
                    created_at=r["occurred_at"],
                )
                for r in event_rows
            ],
            reviews=[self._deserialize_review(row) for row in review_rows],
        )

    def get_run_detail(self, run_id: str) -> RunDetail | None:
        """Get detailed run information including all related records."""
        run = self.get_run(run_id)
        if run is None:
            return None
        with self._connect() as conn:
            phase_rows = conn.execute(
                "SELECT * FROM phases WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
            artifact_rows = conn.execute(
                "SELECT * FROM artifacts WHERE run_id = ?", (run_id,)
            ).fetchall()
            evidence_rows = conn.execute(
                "SELECT * FROM evidences WHERE run_id = ?", (run_id,)
            ).fetchall()
            decision_rows = conn.execute(
                "SELECT * FROM decisions WHERE run_id = ?", (run_id,)
            ).fetchall()
            event_rows = conn.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
            review_rows = conn.execute(
                "SELECT * FROM run_reviews WHERE run_id = ? ORDER BY created_at, id", (run_id,)
            ).fetchall()

        return RunDetail(
            run=run,
            phases=[
                PhaseState(
                    phase_name=r["phase"],
                    status=r["status"],
                    detail=json.loads(r["summary"]) if r["summary"] else {},
                    started_at=r["started_at"],
                    finished_at=r["finished_at"],
                )
                for r in phase_rows
            ],
            artifacts=[
                ArtifactRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    phase_name=r.get("phase", r.get("phase_name", "")),
                    artifact_name=r.get("name", r.get("artifact_name", "")),
                    format=r["format"],
                    schema_name=r.get("schema_name", ""),
                    schema_version=r.get("schema_version", ""),
                    path=r["path"],
                    created_at=r["created_at"],
                )
                for r in artifact_rows
            ],
            evidences=[
                EvidenceRecord(
                    id=r.get("evidence_id", r.get("id", "")),
                    run_id=r["run_id"],
                    complaint_id=r["complaint_id"],
                    cluster_id=r["cluster_id"],
                    quote=r["quote"],
                    reason=r["reason"],
                    source=r.get("source", ""),
                    created_at=r.get("created_at", ""),
                )
                for r in evidence_rows
            ],
            decisions=[
                DecisionRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    phase_name=r.get("phase", r.get("phase_name", "")),
                    decision_key=r.get("decision", r.get("decision_key", "")),
                    decision_value=r.get("decision_value", ""),
                    rationale=r["rationale"],
                    created_at=r.get("decided_at", r.get("created_at", "")),
                )
                for r in decision_rows
            ],
            events=[
                EventRecord(
                    id=r["id"],
                    run_id=r["run_id"],
                    level=r.get("level", "info"),
                    event_type=r["event_type"],
                    message=r.get("message", ""),
                    detail=json.loads(r["payload"]) if r.get("payload") else {},
                    created_at=r["occurred_at"],
                )
                for r in event_rows
            ],
            reviews=[self._deserialize_review(row) for row in review_rows],
        )
