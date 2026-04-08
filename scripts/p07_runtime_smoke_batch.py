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
    parser = argparse.ArgumentParser(description="Run scripted runtime smoke for multiple generated scaffolds.")
    parser.add_argument("--run-id", action="append", dest="run_ids", help="Existing run id with P06 scaffold output. Repeat for multiple runs.")
    parser.add_argument("--regression-set", help="Named built-in regression set, e.g. sample-keywords or runtime-smoke-samples.")
    parser.add_argument("--keyword", help="Optional case-insensitive keyword filter when auto-selecting runs.")
    parser.add_argument("--limit", type=int, default=5, help="Maximum number of auto-selected runs when --run-id is omitted.")
    parser.add_argument(
        "--no-write-report",
        action="store_true",
        help="Do not write research/p07-runtime-smoke-batch.md/json.",
    )
    return parser.parse_args()


def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    result = build_p07_service(ROOT, store).runtime_smoke_batch(
        run_ids=args.run_ids,
        regression_set=args.regression_set,
        keyword=args.keyword,
        limit=args.limit,
        write_research_report=not args.no_write_report,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["overall_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(run())
