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
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run P04 needs judge and select one opportunity.")
    parser.add_argument("--keyword", default="habit tracker", help="Run keyword")
    parser.add_argument("--audience", default="solo builders", help="Optional audience constraint")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable exclusion constraint. Example: --exclude native-mobile",
    )
    parser.add_argument("--limit-per-source", type=int, default=3, help="Records to keep per source during fixture ingestion")
    parser.add_argument("--opportunity-id", default="", help="Optional explicit opportunity id to select")
    return parser.parse_args()


async def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    run = store.create_run(
        keyword=args.keyword,
        constraints={
            "audience": args.audience,
            "exclusions": args.exclude,
        },
    )
    await build_fixture_ingestion_service(ROOT, store).ingest_fixture(run.id, limit_per_source=args.limit_per_source)
    build_p03_service(ROOT, store).cluster_run(run.id)
    judge_service = build_p04_service(ROOT, store)
    judged = judge_service.judge_run(run.id)

    report_path = ROOT / "data" / "runs" / run.id / "artifacts" / "P04" / "opportunity-report.json"
    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    opportunity_id = args.opportunity_id or report_payload["top_opportunity_ids"][0]
    selected = judge_service.select_opportunity(run.id, opportunity_id=opportunity_id)

    print(
        json.dumps(
            {
                "run_id": selected["run"]["id"],
                "current_phase": selected["run"]["current_phase"],
                "phase_statuses": {phase["phase_name"]: phase["status"] for phase in selected["phases"]},
                "selected_opportunity_id": opportunity_id,
                "p04_artifacts": [
                    artifact["path"] for artifact in selected["artifacts"] if artifact["phase_name"] == "P04"
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
