# NeedForge v1.0.0 Release Notes

## Release Scope

This `v1.0.0` release closes the `M001 + M002` product promise:

- evidence-driven keyword-to-PRD pipeline
- durable execution and recovery
- template-aware compatibility and generation
- dual-template release gates
- inspectable runtime smoke and automation audit trails

`M003` has started, but it is explicitly out of the `1.0` release scope. Current M003 work should be read as post-1.0 platform hardening, not unfinished core functionality.

## What Is Stable in 1.0

- `keyword -> evidence -> decision -> PRD -> template -> runnable scaffold`
- control-plane backend and frontend builds
- durable queue / attempt / recovery baseline
- `manual / semi-auto / auto` execution modes
- template registry and template switching with safe rollback semantics
- release-gated `react-fastapi-sqlite` template
- preview-but-gated `nextjs-supabase` template with real runtime-smoke baseline

## Validation Snapshot

Recommended `v1.0.0` acceptance matrix:

```bash
cd /mnt/c/Users/Administrator/Desktop/NeedForge
PYTHONPATH=/tmp/needforge-pydeps:backend python3 -m unittest discover -s tests -p 'test_*.py'
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/m002_p05_release_gate_report.py
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/p07_runtime_smoke_batch.py --regression-set nextjs-supabase-preview
cd /mnt/c/Users/Administrator/Desktop/NeedForge/frontend
npm run build
```

Expected release-gate summary:

- `passed_templates == 2`
- `planned_templates == 0`

## Known Post-1.0 Work

- review-log resolution / ownership / filtering
- cost ledger and cache reuse strategy
- clearer template library / plugin boundary
- stronger diff / limited repair loops

## GitHub Publish Checklist

- initialize the local git repository
- choose public/private repository visibility
- add a real `LICENSE` before public open-source release
- create `v1.0.0` tag and GitHub release using this note
