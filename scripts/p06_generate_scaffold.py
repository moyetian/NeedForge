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
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run P06 scaffold generation.")
    parser.add_argument("--keyword", default="habit tracker", help="Run keyword")
    parser.add_argument("--limit-per-source", type=int, default=3)
    parser.add_argument(
        "--exclude-feature-id",
        action="append",
        default=[],
        help="Repeatable feature exclusion applied before scaffold generation.",
    )
    return parser.parse_args()


async def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    run = store.create_run(keyword=args.keyword, constraints={})
    await build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=args.limit_per_source)
    build_p03_service(ROOT, store).cluster_run(run.id)
    p04 = build_p04_service(ROOT, store)
    p04.judge_run(run.id)
    p04.select_opportunity(run.id, "opp_recovery_first_tracker")
    p05 = build_p05_service(ROOT, store)
    p05.generate_scope(run.id)
    p05.confirm_scope(run.id, excluded_feature_ids=args.exclude_feature_id)
    detail = build_p06_service(ROOT, store).generate_scaffold(run.id)
    print(
        json.dumps(
            {
                "run_id": detail["run"]["id"],
                "current_phase": detail["run"]["current_phase"],
                "phase_statuses": {phase["phase_name"]: phase["status"] for phase in detail["phases"]},
                "p06_artifacts": [artifact["path"] for artifact in detail["artifacts"] if artifact["phase_name"] == "P06"],
                "output_root": f"data/runs/{detail['run']['id']}/output/app",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
