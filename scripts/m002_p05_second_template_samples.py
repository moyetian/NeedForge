#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.p02.service import build_fixture_ingestion_service  # noqa: E402
from app.p03.service import build_p03_service  # noqa: E402
from app.p04.service import build_p04_service  # noqa: E402
from app.p05.service import build_p05_service  # noqa: E402
from app.p06.service import build_p06_service  # noqa: E402
from app.store import ControlPlaneStore, utc_now  # noqa: E402

DEFAULT_KEYWORDS = ["habit tracker", "goal tracker"]
DEFAULT_TEMPLATE_ID = "nextjs-supabase"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate repeatable sample runs for the preview Next.js + Supabase template."
    )
    parser.add_argument("--keyword", action="append", default=[], help="Repeat to override default sample keywords.")
    parser.add_argument("--limit-per-source", type=int, default=3, help="Fixture records to keep per source.")
    parser.add_argument(
        "--output-prefix",
        default="research/m002-p05-second-template-samples",
        help="Output path prefix without extension for the generated JSON/Markdown report.",
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Skip npm install / npm run build for the generated frontend sample apps.",
    )
    return parser.parse_args()


def load_artifact_payload(store: ControlPlaneStore, run_id: str, phase_name: str, artifact_name: str) -> dict[str, Any]:
    detail = store.get_run_detail(run_id)
    candidates = [
        artifact
        for artifact in detail.artifacts
        if artifact.phase_name == phase_name and artifact.artifact_name == artifact_name and artifact.format == "json"
    ]
    if not candidates:
        raise RuntimeError(f"missing artifact {phase_name} {artifact_name}.json for {run_id}")
    payload = json.loads((store.root / candidates[-1].path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"artifact {phase_name} {artifact_name}.json must contain a JSON object")
    return payload


def run_frontend_build(frontend_root: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    env["NPM_CONFIG_CACHE"] = "/tmp/needforge-npm-cache"
    try:
        install = subprocess.run(
            ["npm", "install"],
            cwd=frontend_root,
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
    except subprocess.CalledProcessError as exc:
        return {
            "install": "failed",
            "build": "skipped",
            "install_log": (exc.stderr or exc.stdout or "")[-1000:],
            "build_log": "",
        }
    try:
        build = subprocess.run(
            ["npm", "run", "build"],
            cwd=frontend_root,
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
    except subprocess.CalledProcessError as exc:
        return {
            "install": "passed",
            "build": "failed",
            "install_log": install.stdout[-500:],
            "build_log": (exc.stderr or exc.stdout or "")[-1000:],
        }
    return {
        "install": "passed",
        "build": "passed",
        "install_log": install.stdout[-500:],
        "build_log": build.stdout[-500:],
    }


def render_markdown_report(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# M002 P05 Second Template Samples",
        "",
        f"- Generated At: `{payload['generated_at']}`",
        f"- Template ID: `{payload['template_id']}`",
        f"- Keywords: {', '.join(payload['keywords'])}",
        f"- Sample Count: `{len(payload['samples'])}`",
        "",
    ]
    for sample in payload["samples"]:
        validation_checks = "\n".join(
            f"  - `{name}`: `{status}`" for name, status in sample["validation_checks"].items()
        )
        build_lines = "\n".join(
            f"  - `{name}`: `{status}`" for name, status in sample["frontend_build"].items() if not name.endswith("_log")
        )
        lines.extend(
            [
                f"## {sample['keyword']}",
                "",
                f"- Run ID: `{sample['run_id']}`",
                f"- Product Name: `{sample['product_name']}`",
                f"- Template Contract: `{sample['scaffold_contract_id']}`",
                f"- Included Features: {', '.join(sample['included_feature_ids']) or 'none'}",
                f"- Output Root: `{sample['output_root']}`",
                f"- Validation Checks:\n{validation_checks}",
                f"- Frontend Build:\n{build_lines}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def run() -> int:
    args = parse_args()
    keywords = args.keyword or list(DEFAULT_KEYWORDS)
    store = ControlPlaneStore(ROOT)
    p02 = build_fixture_ingestion_service(ROOT, store)
    p03 = build_p03_service(ROOT, store)
    p04 = build_p04_service(ROOT, store)
    p05 = build_p05_service(ROOT, store)
    p06 = build_p06_service(ROOT, store)

    samples: list[dict[str, Any]] = []
    for keyword in keywords:
        run = store.create_run(keyword, {"template_id": DEFAULT_TEMPLATE_ID, "sample_batch": "M002-P05"})
        asyncio.run(p02.ingest_fixture(run.id, limit_per_source=args.limit_per_source))
        p03.cluster_run(run.id)
        p04.judge_run(run.id)
        opportunity_report = load_artifact_payload(store, run.id, "P04", "opportunity-report")
        selected_opportunity_id = str(opportunity_report["top_opportunity_ids"][0])
        p04.select_opportunity(
            run.id,
            selected_opportunity_id,
            rationale=f"Selected top-ranked opportunity for preview template sample keyword '{keyword}'.",
        )
        p05.generate_scope(run.id)
        p05.confirm_scope(run.id, excluded_feature_ids=[])
        p06.generate_scaffold(run.id)

        prd = load_artifact_payload(store, run.id, "P05", "prd")
        validation = load_artifact_payload(store, run.id, "P06", "validation-report")
        manifest = json.loads((ROOT / validation["output_root"] / "app-manifest.json").read_text(encoding="utf-8"))
        frontend_root = ROOT / validation["output_root"] / "frontend"
        frontend_build = {"install": "skipped", "build": "skipped"}
        if not args.skip_build:
            frontend_build = run_frontend_build(frontend_root)

        samples.append(
            {
                "run_id": run.id,
                "keyword": keyword,
                "product_name": prd["document"]["product_name"],
                "selected_opportunity_id": selected_opportunity_id,
                "template_id": manifest["template_id"],
                "scaffold_contract_id": manifest["scaffold_contract_id"],
                "included_feature_ids": list(manifest["included_feature_ids"]),
                "output_root": validation["output_root"],
                "validation_checks": {item["name"]: item["status"] for item in validation["checks"]},
                "frontend_build": frontend_build,
            }
        )

    payload = {
        "generated_at": utc_now(),
        "template_id": DEFAULT_TEMPLATE_ID,
        "keywords": keywords,
        "samples": samples,
    }

    output_prefix = ROOT / args.output_prefix
    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    output_prefix.with_suffix(".json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    output_prefix.with_suffix(".md").write_text(render_markdown_report(payload), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
