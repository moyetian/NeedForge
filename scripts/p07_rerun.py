#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_fixture_ingestion_service  # noqa: E402
from app.p03.service import build_p03_service  # noqa: E402
from app.p04.service import build_p04_service  # noqa: E402
from app.p05.service import build_p05_service  # noqa: E402
from app.p06.service import build_p06_service  # noqa: E402
from app.p07.service import build_p07_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a rerun from an existing deterministic pipeline.")
    parser.add_argument("--keyword", default="habit tracker")
    parser.add_argument("--target-phase", default="P06")
    return parser.parse_args()


def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    source = store.create_run(args.keyword, {})
    asyncio.run(build_fixture_ingestion_service(ROOT, store).ingest_fixture(source.id, limit_per_source=3))
    build_p03_service(ROOT, store).cluster_run(source.id)
    p04 = build_p04_service(ROOT, store)
    p04.judge_run(source.id)
    p04.select_opportunity(source.id, "opp_recovery_first_tracker")
    p05 = build_p05_service(ROOT, store)
    p05.generate_scope(source.id)
    p05.confirm_scope(source.id, excluded_feature_ids=["feat_reflection_notes"])
    build_p06_service(ROOT, store).generate_scaffold(source.id)

    rerun = build_p07_service(ROOT, store).rerun(source.id, target_phase=args.target_phase)
    print(
        json.dumps(
            {
                "source_run_id": source.id,
                "rerun_run_id": rerun["run"]["id"],
                "target_phase": args.target_phase,
                "phase_statuses": {phase["phase_name"]: phase["status"] for phase in rerun["phases"]},
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
