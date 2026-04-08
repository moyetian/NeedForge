from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.store import ControlPlaneStore


class HistoryAndOpsStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_list_runs_supports_keyword_status_time_and_template_filters(self) -> None:
        queued_run = self.store.create_run("habit tracker", {"template_id": "react-fastapi-sqlite"})
        alt_template_run = self.store.create_run("focus timer", {"template_id": "nextjs-supabase"})
        default_template_run = self.store.create_run("habit coach", {})

        with self.store._connect() as conn:  # noqa: SLF001 - test-only fixture setup
            conn.execute(
                """
                UPDATE runs
                SET status = ?, current_phase = ?, created_at = ?, updated_at = ?
                WHERE id = ?
                """,
                ("queued", "P02", "2026-04-04T01:00:00+00:00", "2026-04-04T01:15:00+00:00", queued_run.id),
            )
            conn.execute(
                """
                UPDATE runs
                SET status = ?, current_phase = ?, created_at = ?, updated_at = ?
                WHERE id = ?
                """,
                ("running", "P05", "2026-04-05T03:00:00+00:00", "2026-04-05T03:20:00+00:00", alt_template_run.id),
            )
            conn.execute(
                """
                UPDATE runs
                SET status = ?, current_phase = ?, created_at = ?, updated_at = ?
                WHERE id = ?
                """,
                ("failed", "P07", "2026-04-06T05:00:00+00:00", "2026-04-06T05:40:00+00:00", default_template_run.id),
            )

        filtered = self.store.list_runs(
            keyword="habit",
            template_id="react-fastapi-sqlite",
            created_after="2026-04-04T00:00:00+00:00",
            created_before="2026-04-06T23:59:59+00:00",
        )
        self.assertEqual([run.id for run in filtered], [default_template_run.id, queued_run.id])

        queued_only = self.store.list_runs(status="queued")
        self.assertEqual([run.id for run in queued_only], [queued_run.id])

        updated_window = self.store.list_runs(
            updated_after="2026-04-05T00:00:00+00:00",
            updated_before="2026-04-05T23:59:59+00:00",
        )
        self.assertEqual([run.id for run in updated_window], [alt_template_run.id])

        limited = self.store.list_runs(template_id="react-fastapi-sqlite", limit=1)
        self.assertEqual(len(limited), 1)
        self.assertEqual(limited[0].id, default_template_run.id)


if __name__ == "__main__":
    unittest.main()
