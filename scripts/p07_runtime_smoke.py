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
    parser = argparse.ArgumentParser(description="Run scripted runtime smoke for an existing generated scaffold.")
    parser.add_argument("--run-id", required=True, help="Existing run id with P06 scaffold output.")
    return parser.parse_args()


def run() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    result = build_p07_service(ROOT, store).runtime_smoke(args.run_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["overall_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(run())
