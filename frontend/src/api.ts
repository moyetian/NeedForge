import { mockArtifactContents, mockRunDetail } from "./mock-data";

export interface RunRecord {
  id: string;
  keyword: string;
  constraints: Record<string, unknown>;
  status: string;
  current_phase: string;
  created_at: string;
  updated_at: string;
  last_error_code: string | null;
  last_error_message: string | null;
}

export interface TemplateCapabilityDefinition {
  capability: string;
  display_name: string;
  display_name_localized: { en: string; zh: string };
  support_level: string;
  notes: string | null;
  notes_localized: { en: string; zh: string } | null;
}

export interface TemplateDefinition {
  template_id: string;
  name: string;
  name_localized: { en: string; zh: string };
  description: string;
  description_localized: { en: string; zh: string };
  lifecycle: string;
  generation_status: string;
  default_selected: boolean;
  frontend_stack: string;
  backend_stack: string;
  datastore: string;
  capability_schema_name: string;
  capability_schema_version: string;
  capabilities: TemplateCapabilityDefinition[];
  template_guardrails: string[];
  template_guardrails_localized: Array<{ en: string; zh: string }>;
  capability_summary: {
    supported: number;
    planned: number;
    unsupported: number;
  };
}

export interface AutomationSettings {
  mode: string;
  available_modes: string[];
  approval_policy: {
    available_phases: string[];
    required_phases: string[];
    auto_approve_phases: string[];
    phase_policy: Array<{
      phase: string;
      requires_approval: boolean;
      execution_action: string;
    }>;
    is_custom: boolean;
    updated_at: string | null;
    updated_by: string;
  };
  guardrails: {
    llm_token_budget: number;
    usd_budget: number;
    timeout_seconds: number;
    max_retry_attempts: number;
    degrade_strategy: string;
    available_degrade_strategies: string[];
    default_values: {
      llm_token_budget: number;
      usd_budget: number;
      timeout_seconds: number;
      max_retry_attempts: number;
      degrade_strategy: string;
    };
    is_custom: boolean;
    updated_at: string | null;
    updated_by: string;
  };
  current_phase_requires_approval: boolean;
  current_phase_action: string;
}

export interface AutomationDecision {
  phase: string;
  action: string;
  status: string;
  reason: string;
  guardrails: Record<string, unknown>;
  completed_at: string;
  artifact_names?: string[];
  step_index?: number;
  current_phase_before?: string;
  run_status_before?: string;
  current_phase_after?: string;
  run_status_after?: string;
  degradation?: {
    strategy?: string;
    from_mode?: string;
    to_mode?: string;
    reason?: string;
    [key: string]: unknown;
  };
}

export interface AutomationDriveResult {
  run: RunRecord;
  automation: AutomationSettings;
  summary: {
    overall_action: string;
    reason: string;
    executed_steps: number;
    final_phase: string;
    final_status: string;
    max_steps: number;
  };
  decisions: AutomationDecision[];
}

export interface AutomationAuditReport {
  schema: string;
  schema_version: string;
  run_id: string;
  generated_at: string;
  started_at: string;
  finished_at: string;
  drive_request: {
    source: string;
    max_steps: number;
  };
  automation: AutomationSettings;
  summary: AutomationDriveResult["summary"];
  decision_counts: Record<string, number>;
  attempt_summary: {
    total_attempts: number;
    retry_attempts: number;
    latest_attempt_id: string;
    latest_attempt_status: string;
  };
  decisions: AutomationDecision[];
}

export interface RunAttemptRecord {
  id: string;
  run_id: string;
  attempt_number: number;
  status: string;
  trigger: string;
  requested_phase: string | null;
  worker_id: string | null;
  created_at: string;
  started_at: string | null;
  heartbeat_at: string | null;
  finished_at: string | null;
  lease_expires_at: string | null;
  error_code: string | null;
  error_message: string | null;
  metadata: Record<string, unknown>;
}

export interface QueueEntryRecord {
  id: string;
  run_id: string;
  attempt_id: string;
  status: string;
  priority: number;
  available_at: string;
  claimed_at: string | null;
  worker_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkerLeaseRecord {
  worker_id: string;
  status: string;
  run_id: string | null;
  attempt_id: string | null;
  heartbeat_at: string;
  lease_expires_at: string;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface RunAttemptOperationResult {
  attempt: RunAttemptRecord;
  queue_entry: QueueEntryRecord | null;
  worker_lease?: WorkerLeaseRecord | null;
}

export interface AttemptHistoryItem extends RunAttemptRecord {
  queue_entry: QueueEntryRecord | null;
  worker_lease: WorkerLeaseRecord | null;
}

export interface AttemptTimelineEntry {
  attempt_id: string;
  attempt_number: number;
  status: string;
  trigger: string;
  requested_phase: string | null;
  created_at: string;
  started_at: string | null;
  heartbeat_at: string | null;
  finished_at: string | null;
  lease_expires_at: string | null;
  error_code: string | null;
  error_message: string | null;
  queue_entry_id: string;
  queue_status: string;
  queue_priority: number | null;
  queue_available_at: string | null;
  queue_claimed_at: string | null;
  worker_id: string;
  worker_status: string;
  worker_heartbeat_at: string | null;
  worker_lease_expires_at: string | null;
  recovery_reason: string | null;
  retry_from_attempt_id: string | null;
  retry_from_attempt_number: number | null;
}

export interface RunOpsPayload {
  items: AttemptHistoryItem[];
  timeline: AttemptTimelineEntry[];
  summary: {
    total_attempts: number;
    active_attempts: number;
    failed_attempts: number;
    recovered_attempts: number;
    latest_attempt_id: string;
    latest_attempt_status: string;
    latest_queue_status: string;
  };
  queue: {
    items: QueueEntryRecord[];
    total_entries: number;
    active_entries: number;
    status_counts: Record<string, number>;
  };
  workers: {
    items: WorkerLeaseRecord[];
    total_workers: number;
    active_workers: number;
    expired_workers: number;
    status_counts: Record<string, number>;
  };
}

export interface RunListItem extends RunRecord {
  template_id: string;
  automation: AutomationSettings;
  latest_attempt: AttemptHistoryItem | null;
  latest_queue_entry: QueueEntryRecord | null;
  ops: {
    attempt_count: number;
    active_attempt_count: number;
    failed_attempt_count: number;
    queue_depth: number;
    active_worker_count: number;
    latest_attempt_status: string;
    latest_queue_status: string;
  };
}

export interface PhaseState {
  phase_name: string;
  status: string;
  detail: Record<string, unknown>;
  started_at: string | null;
  finished_at: string | null;
}

export interface ArtifactRecord {
  id: string;
  run_id: string;
  phase_name: string;
  artifact_name: string;
  format: string;
  schema_name: string;
  schema_version: string;
  path: string;
  created_at: string;
}

export interface EvidenceRecord {
  id: string;
  run_id: string;
  complaint_id: string;
  cluster_id: string;
  quote: string;
  reason: string;
  source: string;
  created_at: string;
}

export interface DecisionRecord {
  id: string;
  run_id: string;
  phase_name: string;
  decision_key: string;
  decision_value: string;
  rationale: string;
  created_at: string;
}

export interface EventRecord {
  id: string;
  run_id: string;
  level: string;
  event_type: string;
  message: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface ReviewRecord {
  id: string;
  run_id: string;
  review_type: string;
  status: string;
  summary: string;
  detail: string;
  author: string;
  phase_name: string | null;
  artifact_name: string | null;
  artifact_format: string | null;
  created_at: string;
}

export interface RunDetail {
  run: RunRecord;
  automation?: AutomationSettings;
  phases: PhaseState[];
  artifacts: ArtifactRecord[];
  evidences: EvidenceRecord[];
  decisions: DecisionRecord[];
  events: EventRecord[];
  reviews: ReviewRecord[];
  ops?: RunOpsPayload;
}

export interface ArtifactContentRecord {
  artifact: ArtifactRecord;
  content: unknown;
}

export interface RuntimeSmokeReport {
  run_id: string;
  generated_at: string;
  overall_status: string;
  failure_reason?: string;
  frontend: {
    install: { status: string; detail?: string };
    build: { status: string; detail?: string };
  };
  backend: {
    manifest: {
      status: string;
      product_name?: string;
      selected_opportunity_id?: string;
      included_feature_ids?: string[];
    };
    list_habits: { status: string; item_count?: number };
    write_smoke: {
      status: string;
      created_habit_id?: string;
      created_checkin_id?: string;
      post_checkin_state?: Record<string, unknown>;
    };
  };
  notes: string[];
}

export interface DashboardSnapshot {
  runs: RunListItem[];
  detail: RunDetail | null;
  artifactContents: ArtifactContentRecord[];
  templates: TemplateDefinition[];
  usingMock: boolean;
}

export interface RunListFilters {
  keyword?: string;
  status?: string;
  current_phase?: string;
  created_after?: string;
  created_before?: string;
  template_id?: string;
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

function buildUrl(path: string): string {
  return API_BASE_URL ? `${API_BASE_URL}${path}` : path;
}

function buildRunListQuery(filters?: RunListFilters): string {
  if (!filters) {
    return "";
  }
  const params = new URLSearchParams();
  if (filters.keyword) params.set("keyword", filters.keyword);
  if (filters.status) params.set("status", filters.status);
  if (filters.current_phase) params.set("current_phase", filters.current_phase);
  if (filters.created_after) params.set("created_after", filters.created_after);
  if (filters.created_before) params.set("created_before", filters.created_before);
  if (filters.template_id) params.set("template_id", filters.template_id);
  const query = params.toString();
  return query ? `?${query}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildUrl(path), {
    headers: {
      "Content-Type": "application/json"
    },
    ...init
  });

  if (!response.ok) {
    let detail = "";
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      }
    } catch {
      detail = "";
    }
    throw new Error(detail ? `Request failed: ${response.status} ${detail}` : `Request failed: ${response.status}`);
  }

  return (await response.json()) as T;
}

const FALLBACK_TEMPLATES: TemplateDefinition[] = [
  {
    template_id: "react-fastapi-sqlite",
    name: "React + FastAPI + SQLite",
    name_localized: { en: "React + FastAPI + SQLite", zh: "React + FastAPI + SQLite" },
    description: "Current GA template for deterministic single-user CRUD and utility web apps.",
    description_localized: {
      en: "Current GA template for deterministic single-user CRUD and utility web apps.",
      zh: "当前正式可用的模板，面向确定性的单用户 CRUD 与工具型 Web 应用。",
    },
    lifecycle: "active",
    generation_status: "available",
    default_selected: true,
    frontend_stack: "React 18 + Vite + TypeScript",
    backend_stack: "FastAPI + Python 3.12",
    datastore: "SQLite",
    capability_schema_name: "template-capability",
    capability_schema_version: "1.0.0",
    capabilities: [],
    template_guardrails: [],
    template_guardrails_localized: [],
    capability_summary: { supported: 8, planned: 0, unsupported: 0 },
  },
];

export async function loadDashboard(preferredRunId?: string, filters?: RunListFilters): Promise<DashboardSnapshot> {
  try {
    let templates = FALLBACK_TEMPLATES;
    try {
      const templatesResponse = await request<{ items: TemplateDefinition[] }>("/api/templates");
      templates = templatesResponse.items;
    } catch {
      templates = FALLBACK_TEMPLATES;
    }

    const runsResponse = await request<{ items: RunListItem[] }>(`/api/runs${buildRunListQuery(filters)}`);
    const runs = runsResponse.items;
    if (!runs.length) {
      return { runs: [], detail: null, artifactContents: [], templates, usingMock: false };
    }

    const selectedRunId = preferredRunId ?? runs[0].id;
    const detailResponse = await request<{ item: RunDetail }>(`/api/runs/${selectedRunId}`);
    let artifactContents: ArtifactContentRecord[] = [];
    try {
      const contentsResponse = await request<{ items: ArtifactContentRecord[] }>(
        `/api/runs/${selectedRunId}/artifacts/content?format_name=json`
      );
      artifactContents = contentsResponse.items;
    } catch {
      artifactContents = [];
    }

    return { runs, detail: detailResponse.item, artifactContents, templates, usingMock: false };
  } catch {
    const mockRun: RunListItem = {
      ...mockRunDetail.run,
      template_id: "react-fastapi-sqlite",
      automation: mockRunDetail.automation!,
      latest_attempt: null,
      latest_queue_entry: null,
      ops: {
        attempt_count: 0,
        active_attempt_count: 0,
        failed_attempt_count: 0,
        queue_depth: 0,
        active_worker_count: 0,
        latest_attempt_status: "",
        latest_queue_status: "",
      },
    };
    return {
      runs: [mockRun],
      detail: mockRunDetail,
      artifactContents: mockArtifactContents,
      templates: FALLBACK_TEMPLATES,
      usingMock: true
    };
  }
}

export async function createRun(
  keyword: string,
  constraints: Record<string, unknown>,
  automation?: {
    execution_mode?: string;
    required_approval_phases?: string[];
    guardrails?: Record<string, unknown>;
  }
): Promise<RunRecord & { automation?: AutomationSettings }> {
  const response = await request<{ item: RunRecord & { automation?: AutomationSettings } }>("/api/runs", {
    method: "POST",
    body: JSON.stringify({ keyword, constraints, ...automation })
  });
  return response.item;
}

export async function updateAutomationPolicy(
  runId: string,
  payload: {
    execution_mode: string;
    required_approval_phases?: string[];
    guardrails?: Record<string, unknown>;
    updated_by?: string;
  }
): Promise<{ run: RunRecord; automation: AutomationSettings }> {
  const response = await request<{ item: { run: RunRecord; automation: AutomationSettings } }>(
    `/api/runs/${runId}/automation-policy`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
  return response.item;
}

export async function updateRunTemplate(
  runId: string,
  payload: { template_id: string; updated_by?: string }
): Promise<{ run: RunRecord; template: TemplateDefinition; changed: boolean }> {
  const response = await request<{ item: { run: RunRecord; template: TemplateDefinition; changed: boolean } }>(
    `/api/runs/${runId}/template`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
  return response.item;
}

export async function createRunReview(
  runId: string,
  payload: {
    review_type?: string;
    status?: string;
    summary: string;
    detail?: string;
    author?: string;
    phase_name?: string;
    artifact_name?: string;
    artifact_format?: string;
  }
): Promise<ReviewRecord> {
  const response = await request<{ item: ReviewRecord }>(`/api/runs/${runId}/reviews`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function automationDriveRun(
  runId: string,
  payload: { max_steps?: number }
): Promise<AutomationDriveResult> {
  const response = await request<{ item: AutomationDriveResult }>(`/api/runs/${runId}/automation-drive`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function enqueueRun(
  runId: string,
  payload: { requested_phase?: string; priority?: number; metadata?: Record<string, unknown> }
): Promise<RunAttemptOperationResult> {
  const response = await request<{ item: RunAttemptOperationResult }>(`/api/runs/${runId}/enqueue`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function cancelRun(
  runId: string,
  payload: { attempt_id?: string; cancelled_by?: string; reason?: string }
): Promise<RunAttemptOperationResult> {
  const response = await request<{ item: RunAttemptOperationResult }>(`/api/runs/${runId}/cancel`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function retryRun(
  runId: string,
  payload: { attempt_id?: string; requested_phase?: string; priority?: number; metadata?: Record<string, unknown> }
): Promise<RunAttemptOperationResult> {
  const response = await request<{ item: RunAttemptOperationResult }>(`/api/runs/${runId}/retry`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function recoverRun(
  runId: string,
  payload: { attempt_id?: string; recovery_reason?: string }
): Promise<RunAttemptOperationResult> {
  const response = await request<{ item: RunAttemptOperationResult }>(`/api/runs/${runId}/recover`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return response.item;
}

export async function runRuntimeSmoke(runId: string): Promise<RuntimeSmokeReport> {
  const response = await request<{ item: { runtime_smoke_report: RuntimeSmokeReport } }>(
    `/api/runs/${runId}/runtime-smoke`,
    {
      method: "POST"
    }
  );
  return response.item.runtime_smoke_report;
}

export async function seedDemoRun(runId: string): Promise<RunDetail> {
  const response = await request<{ item: RunDetail }>(`/api/runs/${runId}/demo-artifacts`, {
    method: "POST"
  });
  return response.item;
}

export function formatTimestamp(value: string | null): string {
  if (!value) {
    return "Not started";
  }

  return new Date(value).toLocaleString();
}
