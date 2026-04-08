#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p07.service import build_p07_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a rerun from an existing run id.")
    parser.add_argument("--source-run-id", required=True, help="Existing run id to replay from.")
    parser.add_argument("--target-phase", default="P06", help="Replay target phase, default P06.")
    parser.add_argument("--mode-override", choices=["fixture", "live"], help="Optional P02 mode override.")
    return parser.parse_args()


def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    detail = build_p07_service(ROOT, store).rerun(
        args.source_run_id,
        target_phase=args.target_phase,
        mode_override=args.mode_override,
    )
    print(
        json.dumps(
            {
                "source_run_id": args.source_run_id,
                "rerun_run_id": detail["run"]["id"],
                "target_phase": args.target_phase,
                "mode_override": args.mode_override,
                "phase_statuses": {phase["phase_name"]: phase["status"] for phase in detail["phases"]},
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
