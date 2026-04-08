# Changelog

## v1.0.0 - 2026-04-08

NeedForge `v1.0.0` marks the first release where the product is no longer just a milestone prototype. The `M001 + M002` scope is now closed with a durable execution model, a template-aware control plane, and two validated template release-gate baselines.

### Added

- Durable queue / attempt / worker lease execution model with recovery, retry, cancel, and history APIs.
- `manual / semi-auto / auto` automation modes with approval policy, guardrails, and automation audit artifacts.
- Template registry, scaffold contracts, smoke gates, and release gate APIs.
- Second template support for `nextjs-supabase` preview scaffold generation.
- Template-specific runtime smoke baseline for the preview Next.js + Supabase template.
- Collaboration review-log baseline for run / phase / artifact scoped operator review entries.

### Changed

- Promoted control-plane backend and frontend package versions to `1.0.0`.
- Aligned template switching with a safe rollback-to-`P05` reconciliation rule instead of a hard post-`P05` lock.
- Updated project documentation to describe the current `M001 + M002` completed baseline and `M003/P01` kickoff.

### Fixed

- Automation now ignores stale `P05/P06/P07` artifacts created before a template change.
- Retry / rerun / enqueue now cap requested execution to the required reconciliation phase after template updates.
- Release gate status for the second template now reads from the real `nextjs-supabase-preview` runtime smoke baseline.
