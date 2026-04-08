#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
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

DEFAULT_KEYWORDS = ["habit tracker", "routine tracker", "goal tracker"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run fixture-backed sample keywords through P06 and write a summary report.")
    parser.add_argument("--keyword", action="append", default=[], help="Repeat to override the default sample keywords.")
    parser.add_argument("--limit-per-source", type=int, default=3, help="Fixture records to keep per source.")
    parser.add_argument(
        "--exclude-feature-id",
        action="append",
        default=["feat_reflection_notes"],
        help="Repeatable feature exclusion applied only when the feature is in scope.",
    )
    parser.add_argument(
        "--output-prefix",
        default="research/p07-sample-keywords",
        help="Output path prefix without extension for the generated JSON/Markdown report.",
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


def render_markdown_report(payload: dict[str, Any]) -> str:
    lines = []
    for sample in payload["samples"]:
        checks = "\n".join(f"  - `{name}`: `{status}`" for name, status in sample["validation_checks"].items())
        p0_features = ", ".join(sample["p0_feature_ids"]) or "none"
        excluded = ", ".join(sample["excluded_feature_ids"]) or "none"
        lines.append(
            f"## {sample['keyword']}\n\n"
            f"- Run ID: `{sample['run_id']}`\n"
            f"- Selected Opportunity: `{sample['selected_opportunity_id']}`\n"
            f"- Product Name: `{sample['product_name']}`\n"
            f"- Product Thesis: {sample['product_thesis']}\n"
            f"- P0 Features: {p0_features}\n"
            f"- Excluded Features: {excluded}\n"
            f"- Output Root: `{sample['output_root']}`\n"
            f"- Validation Checks:\n{checks}\n"
        )

    return (
        "# P07 Sample Keywords\n\n"
        f"- Generated At: `{payload['generated_at']}`\n"
        f"- Keywords: {', '.join(payload['keywords'])}\n"
        f"- Sample Count: `{len(payload['samples'])}`\n\n"
        + "\n".join(lines)
    )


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
        run = store.create_run(keyword, {"sample_batch": "P07"})
        asyncio.run(p02.ingest_fixture(run.id, limit_per_source=args.limit_per_source))
        p03.cluster_run(run.id)
        p04.judge_run(run.id)
        opportunity_report = load_artifact_payload(store, run.id, "P04", "opportunity-report")
        selected_opportunity_id = str(opportunity_report["top_opportunity_ids"][0])
        p04.select_opportunity(
            run.id,
            selected_opportunity_id,
            rationale=f"Selected top-ranked opportunity for sample keyword '{keyword}'.",
        )

        p05.generate_scope(run.id)
        feature_map = load_artifact_payload(store, run.id, "P05", "feature-map")
        included_ids = {
            str(feature["feature_id"])
            for feature in feature_map["features"]
            if feature["status"] in {"proposed", "included"}
        }
        excluded_feature_ids = [feature_id for feature_id in args.exclude_feature_id if feature_id in included_ids]
        p05.confirm_scope(run.id, excluded_feature_ids=excluded_feature_ids)
        p06.generate_scaffold(run.id)

        prd = load_artifact_payload(store, run.id, "P05", "prd")
        validation = load_artifact_payload(store, run.id, "P06", "validation-report")
        samples.append(
            {
                "run_id": run.id,
                "keyword": keyword,
                "selected_opportunity_id": selected_opportunity_id,
                "product_name": prd["document"]["product_name"],
                "product_thesis": prd["document"]["product_thesis"],
                "p0_feature_ids": list(prd["document"]["p0_feature_ids"]),
                "excluded_feature_ids": excluded_feature_ids,
                "output_root": validation["output_root"],
                "validation_checks": {item["name"]: item["status"] for item in validation["checks"]},
            }
        )

    payload = {
        "generated_at": utc_now(),
        "keywords": keywords,
        "samples": samples,
    }

    output_prefix = ROOT / args.output_prefix
    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    output_prefix.with_suffix(".json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    output_prefix.with_suffix(".md").write_text(render_markdown_report(payload).rstrip() + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
