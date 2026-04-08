# NeedForge

[中文说明](README.zh-CN.md)

![release](https://img.shields.io/badge/release-v1.0.0-1f6feb)
![license](https://img.shields.io/badge/license-MIT-2ea44f)
![templates](https://img.shields.io/badge/templates-2_gated-8250df)
![tests](https://img.shields.io/badge/tests-112_passing-2da44e)
![scope](https://img.shields.io/badge/scope-M001%20%2B%20M002_complete-0a7ea4)

> Build evidence before code.
>
> `keyword -> evidence pack -> validated needs -> PRD -> approved feature map -> runnable scaffold`

NeedForge is an evidence-driven product workshop for independent developers. It does not try to generate an entire product from a vague prompt in one shot. Instead, it turns a keyword into a reviewable chain of evidence, decisions, product scope, and a runnable web scaffold.

`v1.0.0` closes the `M001 + M002` scope. That means the core pipeline, durable execution baseline, template-aware generation, and dual-template release gates are in place. `M003` has already started, but it is post-1.0 platform hardening rather than unfinished core functionality.

## Quick Links

- [Release Snapshot](#release-snapshot)
- [What NeedForge Actually Does](#what-needforge-actually-does)
- [Try A Real Sample Run](#try-a-real-sample-run)
- [Validation And Release Evidence](#validation-and-release-evidence)
- [API Highlights](#api-highlights)
- [Documentation Map](#documentation-map)

## Core Flow

```mermaid
flowchart LR
    A[Keyword + Constraints] --> B[Evidence Ingestion]
    B --> C[Pain Clustering]
    C --> D[Opportunity Selection]
    D --> E[PRD + Feature Map]
    E --> F[Template Selection]
    F --> G[Runnable Scaffold]
    G --> H[Runtime Smoke + Release Gates]
```

## Release Snapshot

| Item | Current status |
|------|----------------|
| Version | `v1.0.0` |
| Core scope | `M001 + M002` complete |
| Control plane | React + Vite + FastAPI + SQLite |
| Stable execution model | Durable queue / attempt / recovery |
| Automation modes | `manual`, `semi-auto`, `auto` |
| Release-gated templates | `react-fastapi-sqlite`, `nextjs-supabase` |
| Current post-1.0 work | `M003 / P01` collaboration review-log baseline |

## What NeedForge Actually Does

1. You start with a keyword and optional constraints.
2. NeedForge collects or replays evidence sources and normalizes complaint records.
3. It clusters pain points and ranks opportunities.
4. It converts the selected opportunity into a traceable PRD and feature map.
5. It generates a runnable scaffold from a constrained template.
6. It validates the result with smoke tests, release gates, and audit trails.

The important point is that every step is meant to stay inspectable. NeedForge emits artifacts, not just a final answer.

## At A Glance

| Question | Answer |
|----------|--------|
| Who is this for? | Independent developers and small teams who want a research-backed MVP starting point |
| What does it generate? | Runnable web scaffolds from constrained templates |
| What keeps it honest? | Evidence traceability, versioned schemas, smoke gates, and release gates |
| What is stable in 1.0? | Durable execution, template-aware generation, and two release-gated templates |
| What is intentionally deferred? | Arbitrary stacks, native app factories, unrestricted autonomous generation |

## Why This Is Different

- It does not skip directly from prompt to code.
- It keeps evidence traceability through the product-definition stages.
- It uses constrained templates instead of freeform arbitrary-stack generation.
- It has release-gate thinking built into the control plane, not only into generated output.
- It records retries, attempts, automation decisions, and review logs as first-class state.

## What Is Included In 1.0

### Core product baseline

- Evidence-driven `keyword -> PRD -> scaffold` pipeline
- Standardized artifact store and versioned schemas
- Fixture-backed and live-smoke-backed ingestion paths
- Opportunity selection and scope confirmation flow
- Deterministic scaffold generation and runtime validation

### Platform baseline

- Durable queue / attempt / worker lease model
- Recovery, cancel, retry, and history APIs
- `manual / semi-auto / auto` automation with guardrails
- Template registry, scaffold contracts, smoke gates, and release gates
- Safe rollback semantics after template switching
- Structured review-log entries scoped to run / phase / artifact

## Stable Templates In 1.0

| Template ID | Status | Role in 1.0 |
|-------------|--------|-------------|
| `react-fastapi-sqlite` | active | Default GA-style template for deterministic utility apps |
| `nextjs-supabase` | preview but release-gated | Second template with real preview runtime-smoke baseline and release-gate coverage |

## Quick Start

### Prerequisites

- Python `3.12+`
- Node.js `20+`

### Environment

- `OPENAI_API_KEY` is required for the LLM-backed `P03-P06` path.
- Fixture-backed flows, most unit tests, and the control-plane UI can still be exercised without a live API key.

### Backend

```bash
cd backend
pip install -e .
uvicorn app.main:app --reload
```

Backend URL: `http://localhost:8000`

Health check:

```bash
curl http://localhost:8000/health
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend URL: `http://localhost:5173`

## Try A Real Sample Run

The most reliable local sample is the default template with fixture-backed evidence ingestion.

Keyword:

```text
habit tracker
```

Constraints JSON:

```json
{
  "audience": "solo builders",
  "exclusions": ["native-mobile"],
  "p02_execution": {
    "mode": "fixture",
    "sources": ["reddit", "hn-algolia"],
    "limit_per_source": 3
  }
}
```

Recommended selections in the control plane:

- Template: `react-fastapi-sqlite`
- Execution mode: `auto`

Expected outcome:

- `Run Automation` advances the run to `P06`
- `Runtime Smoke` becomes available
- The generated scaffold can complete scripted runtime smoke

## Validation And Release Evidence

### Run tests

```bash
cd backend
pip install -e ".[dev]"
pytest ../tests/
```

### 1.0 validation matrix

```bash
cd /mnt/c/Users/Administrator/Desktop/NeedForge
PYTHONPATH=/tmp/needforge-pydeps:backend python3 -m unittest discover -s tests -p 'test_*.py'
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/m002_p05_release_gate_report.py
PYTHONPATH=/tmp/needforge-pydeps:backend python3 scripts/p07_runtime_smoke_batch.py --regression-set nextjs-supabase-preview
cd /mnt/c/Users/Administrator/Desktop/NeedForge/frontend
npm run build
```

Current `v1.0.0` acceptance target:

- `passed_templates == 2`
- `planned_templates == 0`

## Key Outputs

Every run is expected to produce inspectable artifacts such as:

| Stage | Main outputs |
|-------|--------------|
| Evidence | `complaint-records`, `source-collection-report` |
| Analysis | `pain-points`, `opportunity-report`, `selected-opportunity` |
| Scope | `prd`, `feature-map` |
| Generation | `output/app/`, `app-manifest.json`, `validation-report` |
| Validation | `runtime-smoke-report`, release-gate summaries, automation audit artifacts |

## Repository Guide

<details>
<summary>Top-level structure</summary>

```text
.
├── backend/              # FastAPI control-plane backend
├── frontend/             # React control-plane UI
├── schemas/              # Versioned contracts and artifact schemas
├── scripts/              # CLI workflows and regression entry points
├── tests/                # Unit and integration regression suite
├── fixtures/             # Fixture-backed sample inputs
├── PROJECT.md            # Product definition
├── ROADMAP.md            # Milestones and phases
├── STATE.md              # Current state dashboard
├── DECISIONS.md          # ADR log
├── OPERATIONS.md         # Operator runbook
└── TROUBLESHOOTING.md    # Failure and recovery notes
```

</details>

## API Highlights

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check |
| `POST` | `/api/runs` | Create a run |
| `GET` | `/api/runs` | List runs with filters and ops summaries |
| `GET` | `/api/runs/{run_id}` | Full run detail, including ops and review logs |
| `POST` | `/api/runs/{run_id}/template` | Update template selection |
| `POST` | `/api/runs/{run_id}/automation-drive` | Trigger automation coordinator |
| `POST` | `/api/runs/{run_id}/runtime-smoke` | Run scripted runtime smoke |
| `GET` | `/api/runs/{run_id}/reviews` | List structured review-log entries |
| `POST` | `/api/runs/{run_id}/reviews` | Add a review-log entry |
| `GET` | `/api/release-gates` | List template release-gate summaries |
| `GET` | `/api/smoke-gates` | List template smoke-gate plans |

## Public Package Note

The public release package intentionally omits internal planning, workflow, and operator-runbook documents. The published repository keeps the runnable code, tests, fixtures, release notes, and the core product-facing README only.

## What 1.0 Is Not

`v1.0.0` does not mean:

- arbitrary-stack code generation
- native mobile app factory output
- full autonomous product generation with no human checkpoints
- team collaboration workflows beyond the current review-log baseline
- unlimited self-healing or infinite repair loops

## License

This project is released under the [MIT License](LICENSE).
