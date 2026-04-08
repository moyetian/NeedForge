#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_live_smoke_batch_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run batch live-smoke P02 evidence ingestion with fixed regression plans.")
    parser.add_argument("--list-plans", action="store_true", help="List built-in live smoke plans and exit.")
    parser.add_argument("--plan", default="sample-keywords-live", help="Built-in live smoke plan name.")
    parser.add_argument(
        "--output-prefix",
        help="Optional output path prefix without extension. Defaults to research/p02-live-smoke-<plan>.",
    )
    return parser.parse_args()


def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    service = build_live_smoke_batch_service(ROOT, store)
    if args.list_plans:
        print(json.dumps({"items": service.list_plans()}, indent=2, ensure_ascii=False))
        return 0

    result = service.run_plan(plan_name=args.plan, output_prefix=args.output_prefix)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["overall_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(run())
