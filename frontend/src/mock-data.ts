import type { ArtifactContentRecord, RunDetail } from "./api";

export const mockRunDetail: RunDetail = {
  run: {
    id: "run_demo_p01",
    keyword: "habit tracker",
    constraints: {
      audience: "solo builders",
      exclusions: ["native mobile", "multiplayer"]
    },
    status: "completed",
    current_phase: "P01",
    created_at: "2026-03-28T09:40:58Z",
    updated_at: "2026-03-28T09:40:58Z",
    last_error_code: null,
    last_error_message: null
  },
  automation: {
    mode: "manual",
    available_modes: ["manual", "semi-auto", "auto"],
    approval_policy: {
      available_phases: ["P02", "P03", "P04", "P05", "P06", "P07"],
      required_phases: ["P02", "P03", "P04", "P05", "P06", "P07"],
      auto_approve_phases: [],
      phase_policy: [
        { phase: "P02", requires_approval: true, execution_action: "approval_required" },
        { phase: "P03", requires_approval: true, execution_action: "approval_required" },
        { phase: "P04", requires_approval: true, execution_action: "approval_required" },
        { phase: "P05", requires_approval: true, execution_action: "approval_required" },
        { phase: "P06", requires_approval: true, execution_action: "approval_required" },
        { phase: "P07", requires_approval: true, execution_action: "approval_required" }
      ],
      is_custom: false,
      updated_at: null,
      updated_by: ""
    },
    guardrails: {
      llm_token_budget: 250000,
      usd_budget: 25,
      timeout_seconds: 7200,
      max_retry_attempts: 0,
      degrade_strategy: "strict",
      available_degrade_strategies: ["strict", "phase-safe", "best-effort"],
      default_values: {
        llm_token_budget: 250000,
        usd_budget: 25,
        timeout_seconds: 7200,
        max_retry_attempts: 0,
        degrade_strategy: "strict"
      },
      is_custom: false,
      updated_at: null,
      updated_by: ""
    },
    current_phase_requires_approval: false,
    current_phase_action: "auto_advance"
  },
  phases: [
    {
      phase_name: "P01",
      status: "completed",
      detail: {
        mode: "fixture",
        artifacts: ["run-summary", "progress-snapshot"]
      },
      started_at: "2026-03-28T09:40:58Z",
      finished_at: "2026-03-28T09:40:58Z"
    },
    {
      phase_name: "P02",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    },
    {
      phase_name: "P03",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    },
    {
      phase_name: "P04",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    },
    {
      phase_name: "P05",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    },
    {
      phase_name: "P06",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    },
    {
      phase_name: "P07",
      status: "pending",
      detail: {},
      started_at: null,
      finished_at: null
    }
  ],
  artifacts: [
    {
      id: "art_demo_summary_json",
      run_id: "run_demo_p01",
      phase_name: "P01",
      artifact_name: "run-summary",
      format: "json",
      schema_name: "run-summary",
      schema_version: "1.0.0",
      path: "data/runs/run_demo_p01/artifacts/P01/run-summary.json",
      created_at: "2026-03-28T09:40:58Z"
    },
    {
      id: "art_demo_summary_md",
      run_id: "run_demo_p01",
      phase_name: "P01",
      artifact_name: "run-summary",
      format: "md",
      schema_name: "run-summary",
      schema_version: "1.0.0",
      path: "data/runs/run_demo_p01/artifacts/P01/run-summary.md",
      created_at: "2026-03-28T09:40:58Z"
    },
    {
      id: "art_demo_progress_json",
      run_id: "run_demo_p01",
      phase_name: "P01",
      artifact_name: "progress-snapshot",
      format: "json",
      schema_name: "progress-snapshot",
      schema_version: "1.0.0",
      path: "data/runs/run_demo_p01/artifacts/P01/progress-snapshot.json",
      created_at: "2026-03-28T09:40:58Z"
    },
    {
      id: "art_demo_progress_md",
      run_id: "run_demo_p01",
      phase_name: "P01",
      artifact_name: "progress-snapshot",
      format: "md",
      schema_name: "progress-snapshot",
      schema_version: "1.0.0",
      path: "data/runs/run_demo_p01/artifacts/P01/progress-snapshot.md",
      created_at: "2026-03-28T09:40:58Z"
    }
  ],
  evidences: [
    {
      id: "evd_demo_001",
      run_id: "run_demo_p01",
      complaint_id: "cmp_google_play_habit_tracker_001",
      cluster_id: "cluster_onboarding_friction",
      quote: "I stop using habit apps after three days because the setup feels heavy.",
      reason: "Highlights first-session activation friction before any value appears.",
      source: "google-play",
      created_at: "2026-03-28T09:40:58Z"
    },
    {
      id: "evd_demo_002",
      run_id: "run_demo_p01",
      complaint_id: "cmp_reddit_habit_tracker_014",
      cluster_id: "cluster_recovery_flow",
      quote: "Most trackers punish me for missing a day instead of helping me recover.",
      reason: "Signals demand for softer recovery loops rather than streak shame.",
      source: "reddit",
      created_at: "2026-03-28T09:40:58Z"
    }
  ],
  decisions: [
    {
      id: "dec_demo_001",
      run_id: "run_demo_p01",
      phase_name: "P01",
      decision_key: "execution-mode",
      decision_value: "fixture-demo",
      rationale: "P01 proves the run model and artifact contracts before live adapters exist.",
      created_at: "2026-03-28T09:40:58Z"
    }
  ],
  events: [
    {
      id: "evt_demo_001",
      run_id: "run_demo_p01",
      level: "info",
      event_type: "run-created",
      message: "Run created and waiting for P01 execution.",
      detail: {
        phase: "P01"
      },
      created_at: "2026-03-28T09:40:58Z"
    },
    {
      id: "evt_demo_002",
      run_id: "run_demo_p01",
      level: "info",
      event_type: "run-status",
      message: "P01 fixture execution completed.",
      detail: {
        phase: "P01",
        status: "completed"
      },
      created_at: "2026-03-28T09:40:58Z"
    }
  ],
  reviews: [
    {
      id: "rev_demo_001",
      run_id: "run_demo_p01",
      review_type: "question",
      status: "open",
      summary: "Need to confirm whether the first shipped template should keep explicit evidence IDs in the generated README.",
      detail: "If README keeps evidence IDs, generated output stays reviewable outside the control plane. If not, we should capture that tradeoff in the template contract.",
      author: "demo-reviewer",
      phase_name: "P01",
      artifact_name: "run-summary",
      artifact_format: "json",
      created_at: "2026-03-28T10:00:00Z",
    }
  ]
};

export const mockArtifactContents: ArtifactContentRecord[] = [
  {
    artifact: mockRunDetail.artifacts[0],
    content: {
      schema: "run-summary",
      schema_version: "1.0.0",
      run: {
        id: "run_demo_p01",
        keyword: "habit tracker",
        status: "completed",
        current_phase: "P01"
      },
      counts: {
        artifacts: 4,
        evidences: 2,
        decisions: 1
      },
      artifacts: [
        { name: "run-summary", formats: ["json", "md"] },
        { name: "progress-snapshot", formats: ["json", "md"] }
      ],
      notes: [
        "P01 completed with deterministic fixture data.",
        "P02 adapters can now target the shared run and artifact contracts."
      ]
    }
  },
  {
    artifact: mockRunDetail.artifacts[2],
    content: {
      schema: "progress-snapshot",
      schema_version: "1.0.0",
      run_id: "run_demo_p01",
      current_phase: "P01",
      phase_statuses: [
        {
          phase: "P01",
          status: "completed",
          summary: "Run model, artifact schema, API skeleton, and UI shell are in place."
        },
        {
          phase: "P02",
          status: "pending",
          summary: "Waiting for upstream phase handoff."
        }
      ],
      next_action: "Install runtime dependencies, smoke the control plane, then start P02 adapters."
    }
  }
];
