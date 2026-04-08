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
    parser = argparse.ArgumentParser(description="Seed a fixture-backed P01 run.")
    parser.add_argument("--keyword", default="habit tracker", help="Run keyword")
    parser.add_argument("--audience", default="solo builders", help="Optional audience constraint")
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable exclusion constraint. Example: --exclude native-mobile",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    detail = store.seed_demo_run(
        keyword=args.keyword,
        constraints={
            "audience": args.audience,
            "exclusions": args.exclude,
        },
    )

    summary = {
        "run_id": detail.run.id,
        "keyword": detail.run.keyword,
        "status": detail.run.status,
        "current_phase": detail.run.current_phase,
        "artifact_paths": [artifact.path for artifact in detail.artifacts],
        "evidence_count": len(detail.evidences),
        "decision_count": len(detail.decisions),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
