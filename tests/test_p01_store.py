"""ControlPlaneStore tests that run under standard unittest discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.store import ControlPlaneStore


class ControlPlaneStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)
        self.store = ControlPlaneStore(self.root / "test.db")

    def tearDown(self) -> None:
        self.store.close()
        self._temp_dir.cleanup()

    def test_create_run_returns_correct_fields(self) -> None:
        run = self.store.create_run(keyword="habit tracker")
        self.assertTrue(run.id.startswith("run_"))
        self.assertEqual(run.keyword, "habit tracker")
        self.assertEqual(run.status, "pending")
        self.assertEqual(run.current_phase, "P01")
        self.assertEqual(run.constraints, {})

    def test_get_run_retrieves_created_run(self) -> None:
        created = self.store.create_run(keyword="focus timer")
        fetched = self.store.get_run(created.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.id, created.id)
        self.assertEqual(fetched.keyword, "focus timer")

    def test_get_run_returns_none_for_unknown_id(self) -> None:
        self.assertIsNone(self.store.get_run("run_doesnotexist"))

    def test_list_runs_returns_created_runs(self) -> None:
        self.store.create_run(keyword="expense tracker")
        self.store.create_run(keyword="meal planner")
        runs = self.store.list_runs()
        self.assertEqual(len(runs), 2)
        self.assertEqual({run.keyword for run in runs}, {"expense tracker", "meal planner"})

    def test_create_run_initialises_all_phases(self) -> None:
        run = self.store.create_run(keyword="journal app")
        view = self.store.get_run_view(run.id)
        self.assertIsNotNone(view)
        assert view is not None
        self.assertEqual([phase.phase_name for phase in view.phases], ["P01", "P02", "P03", "P04", "P05", "P06", "P07"])
        self.assertTrue(all(phase.status == "pending" for phase in view.phases))

    def test_create_run_with_constraints(self) -> None:
        constraints = {"target_user": "students", "exclude": "enterprise"}
        run = self.store.create_run(keyword="study planner", constraints=constraints)
        fetched = self.store.get_run(run.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.constraints, constraints)

    def test_store_accepts_project_root_and_uses_default_db_path(self) -> None:
        temp_root = self.root / "project-root"
        temp_root.mkdir(parents=True, exist_ok=True)
        store = ControlPlaneStore(temp_root)
        try:
            run = store.create_run(keyword="habit tracker")
            self.assertTrue(run.id.startswith("run_"))
            self.assertEqual(store.root, temp_root)
            self.assertEqual(store._db_path, temp_root / "data" / "needforge.db")
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
