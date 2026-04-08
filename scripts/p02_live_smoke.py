#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_live_ingestion_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run live-smoke P02 evidence ingestion.")
    parser.add_argument("--keyword", default="habit tracker", help="Run keyword")
    parser.add_argument("--audience", default="solo builders", help="Optional audience constraint")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable exclusion constraint. Example: --exclude native-mobile",
    )
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Optional source override. Repeat to choose multiple sources.",
    )
    parser.add_argument("--limit-per-source", type=int, default=2, help="Records to keep per source")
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
    service = build_live_ingestion_service(store)
    detail = await service.ingest_live(
        run_id=run.id,
        sources=args.source or None,
        limit_per_source=args.limit_per_source,
    )
    phase_map = {phase["phase_name"]: phase["status"] for phase in detail["phases"]}
    report_paths = [artifact["path"] for artifact in detail["artifacts"] if artifact["phase_name"] == "P02"]
    print(
        json.dumps(
            {
                "run_id": detail["run"]["id"],
                "keyword": detail["run"]["keyword"],
                "run_status": detail["run"]["status"],
                "current_phase": detail["run"]["current_phase"],
                "phase_statuses": phase_map,
                "artifacts": report_paths,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
