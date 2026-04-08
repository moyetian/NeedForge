#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.recovery import build_attempt_recovery_service  # noqa: E402
from app.store import ControlPlaneStore  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recover stale attempts with expired worker leases.")
    parser.add_argument("--limit", type=int, help="Optional max number of stale attempts to recover.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    store = ControlPlaneStore(ROOT)
    result = build_attempt_recovery_service(store).recover_stale_attempts(limit=args.limit)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
