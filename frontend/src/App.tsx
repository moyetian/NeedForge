import { useEffect, useState } from "react";
import "./styles.css";
import {
  loadDashboard,
  createRun,
  createRunReview,
  updateRunTemplate,
  updateAutomationPolicy,
  automationDriveRun,
  enqueueRun,
  cancelRun,
  retryRun,
  recoverRun,
  runRuntimeSmoke,
  formatTimestamp,
  type DashboardSnapshot,
  type RunListItem,
  type RunListFilters,
  type AutomationSettings,
  type AutomationDriveResult,
  type AutomationAuditReport,
  type PhaseState,
  type ArtifactRecord,
  type AttemptHistoryItem,
  type AttemptTimelineEntry,
  type RunOpsPayload,
  type ReviewRecord,
  type RuntimeSmokeReport,
  type TemplateDefinition,
} from "./api";

const PHASES = ["P01", "P02", "P03", "P04", "P05", "P06", "P07"];
const APPROVAL_PHASES = PHASES.filter((phase) => phase !== "P01");

const EXECUTION_MODE_LABEL: Record<string, { en: string; zh: string }> = {
  manual: { en: "Manual", zh: "手动" },
  "semi-auto": { en: "Semi-auto", zh: "半自动" },
  auto: { en: "Auto", zh: "自动" },
};

const AUTOMATION_DECISION_LABEL: Record<string, { en: string; zh: string }> = {
  execute: { en: "Execute", zh: "执行" },
  executed: { en: "Executed", zh: "已执行" },
  approval_required: { en: "Approval", zh: "待审批" },
  guardrail_blocked: { en: "Blocked", zh: "被护栏拦截" },
  stopped: { en: "Stopped", zh: "已停止" },
  max_steps_reached: { en: "Max Steps", zh: "达到步数上限" },
};

const STATUS_LABEL: Record<string, { en: string; zh: string }> = {
  open:      { en: "Open",      zh: "待处理" },
  resolved:  { en: "Resolved",  zh: "已解决" },
  cancelled: { en: "Cancelled", zh: "已取消" },
  claimed:   { en: "Claimed",   zh: "已领取" },
  completed: { en: "Completed", zh: "已完成" },
  expired:   { en: "Expired",   zh: "已过期" },
  idle:      { en: "Idle",      zh: "空闲" },
  queued:    { en: "Queued",    zh: "排队中" },
  recovering:{ en: "Recovering",zh: "恢复中" },
  running:   { en: "Running",   zh: "运行中" },
  pending:   { en: "Pending",   zh: "待执行" },
  passed:    { en: "Passed",    zh: "通过" },
  failed:    { en: "Failed",    zh: "失败" },
};

const REVIEW_TYPE_LABEL: Record<string, { en: string; zh: string }> = {
  note: { en: "Note", zh: "备注" },
  question: { en: "Question", zh: "问题" },
  risk: { en: "Risk", zh: "风险" },
  approval: { en: "Approval", zh: "审批" },
};

const PHASE_LABEL: Record<string, { en: string; zh: string }> = {
  P01: { en: "Control Plane",   zh: "控制平面" },
  P02: { en: "Evidence Ingest", zh: "证据采集" },
  P03: { en: "Pain Analysis",   zh: "痛点分析" },
  P04: { en: "Opportunity",     zh: "机会评分" },
  P05: { en: "PRD",             zh: "PRD生成" },
  P06: { en: "Scaffold",        zh: "脚手架" },
  P07: { en: "Validation",      zh: "验证" },
};

const PHASE_ENGINE_LABEL: Record<string, { en: string; zh: string }> = {
  P01: { en: "Orchestrator", zh: "编排器" },
  P02: { en: "Pain Miner", zh: "Pain Miner" },
  P03: { en: "Signal Distiller", zh: "信号蒸馏" },
  P04: { en: "Needs Judge", zh: "Needs Judge" },
  P05: { en: "PRD Designer", zh: "PRD Designer" },
  P06: { en: "Code Builder", zh: "Code Builder" },
  P07: { en: "UX Validator", zh: "UX Validator" },
};

const TEMPLATE_LIFECYCLE_LABEL: Record<string, { en: string; zh: string }> = {
  active: { en: "Active", zh: "启用中" },
  planned: { en: "Planned", zh: "规划中" },
};

const TEMPLATE_GENERATION_STATUS_LABEL: Record<string, { en: string; zh: string }> = {
  available: { en: "Available", zh: "可生成" },
  planned: { en: "Planned", zh: "待实现" },
};

const WORKBENCH_MODULES = [
  {
    key: "pain-miner",
    phase: "P02-P03",
    tool: { en: "Pain Miner", zh: "Pain Miner" },
    title: { en: "Mine complaints into structured signals", zh: "把分散抱怨挖成结构化信号" },
    body: {
      en: "Collect public complaints from Google Play, Reddit, HN, and fallback sources, then compress them into reusable evidence clusters.",
      zh: "从 Google Play、Reddit、HN 与降级来源采集公开抱怨，再压缩成可复用的证据簇。",
    },
    artifact: "complaint-records.json → pain-points.json",
  },
  {
    key: "needs-judge",
    phase: "P04",
    tool: { en: "Needs Judge", zh: "Needs Judge" },
    title: { en: "Score which demand is worth building", zh: "判断哪类需求值得继续做" },
    body: {
      en: "Turn pain clusters into ranked opportunities with explicit rationale instead of pushing every complaint into code generation.",
      zh: "把痛点簇转成有理由、有排序的机会方向，而不是把所有抱怨都直接推给代码生成。",
    },
    artifact: "opportunity-report.json",
  },
  {
    key: "prd-designer",
    phase: "P05",
    tool: { en: "PRD Designer", zh: "PRD Designer" },
    title: { en: "Freeze scope into a traceable product brief", zh: "把范围冻结成可追溯产品说明" },
    body: {
      en: "Generate a PRD and feature map where every included feature still points back to evidence IDs and blocked items stay visible.",
      zh: "生成 PRD 和 feature map，让每个纳入功能仍能追溯到 evidence IDs，并让被阻断功能保持可见。",
    },
    artifact: "prd.json + feature-map.json",
  },
  {
    key: "template-selector",
    phase: "Registry",
    tool: { en: "Stack Selector", zh: "Stack Selector" },
    title: { en: "Select inside a constrained template registry", zh: "在受约束模板注册表内定栈" },
    body: {
      en: "NeedForge does not do arbitrary stack generation anymore. It narrows builds inside verified templates and scaffold contracts.",
      zh: "NeedForge 已不再做任意技术栈生成，而是在受验证的模板和 scaffold contract 内收敛交付。",
    },
    artifact: "template-registry + scaffold-contract",
  },
  {
    key: "code-builder",
    phase: "P06",
    tool: { en: "Code Builder", zh: "Code Builder" },
    title: { en: "Emit a runnable scaffold, not just a spec", zh: "产出可运行脚手架，而不只是规格文档" },
    body: {
      en: "Materialize the approved scope into `output/app/`, write the manifest, and keep the generated app aligned with the selected template.",
      zh: "把已批准范围实体化为 `output/app/`，写入 manifest，并确保生成应用与所选模板保持一致。",
    },
    artifact: "output/app/ + app-manifest.json",
  },
  {
    key: "ux-validator",
    phase: "P07",
    tool: { en: "UX Validator", zh: "UX Validator" },
    title: { en: "Keep runtime and release gates visible", zh: "把运行验证和发布闸门摆到台面上" },
    body: {
      en: "Surface runtime smoke, release gates, and automation audit trails so a run is reviewable after code has been generated.",
      zh: "把 runtime smoke、release gate 和 automation audit 轨迹都摆出来，让一次运行在产出代码后仍可复盘。",
    },
    artifact: "runtime-smoke-report + release-gates",
  },
] as const;

const OUTPUT_CONTRACTS = [
  "pain-points.md/json",
  "opportunity-report.json",
  "prd.md/json",
  "feature-map.md/json",
  "output/app/",
  "validation-report.json",
  "runtime-smoke-report.json",
];

type Locale = "en" | "zh";
type UnknownRecord = Record<string, unknown>;
const TERMINAL_ATTEMPT_STATUSES = new Set(["completed", "failed", "cancelled"]);

function t(map: { en: string; zh: string }, locale: Locale) {
  return map[locale];
}

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asRecord(value: unknown): UnknownRecord | null {
  return isRecord(value) ? value : null;
}

function asRecordArray(value: unknown): UnknownRecord[] {
  return Array.isArray(value)
    ? value.map((item) => asRecord(item)).filter((item): item is UnknownRecord => item !== null)
    : [];
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

function asBoolean(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function artifactKey(phase: string, artifactName: string): string {
  return `${phase}:${artifactName}`;
}

function readLocalizedField(record: UnknownRecord | null, baseKey: string, locale: Locale): string | null {
  const localized = asRecord(record?.[`${baseKey}_localized`]);
  return asString(localized?.[locale]) ?? asString(record?.[baseKey]);
}

function formatList(values: string[], emptyText = "n/a"): string {
  return values.length ? values.join(", ") : emptyText;
}

function formatStatusCounts(value: Record<string, number> | undefined, locale: Locale): string {
  if (!value) {
    return locale === "zh" ? "无" : "n/a";
  }
  const entries = Object.entries(value);
  if (!entries.length) {
    return locale === "zh" ? "无" : "n/a";
  }
  return entries
    .map(([status, count]) => `${t(STATUS_LABEL[status] ?? { en: status, zh: status }, locale)} ${count}`)
    .join(" / ");
}

function phaseOrder(phase: string): number {
  return PHASES.indexOf(phase);
}

function isRuntimeSmokeReport(value: unknown): value is RuntimeSmokeReport {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return typeof candidate.run_id === "string" && typeof candidate.generated_at === "string";
}

function isAutomationAuditReport(value: unknown): value is AutomationAuditReport {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return candidate.schema === "automation-audit-log" && typeof candidate.run_id === "string";
}

function isRecoverableAttempt(entry: AttemptTimelineEntry | null): boolean {
  if (!entry) {
    return false;
  }
  if (!(entry.status === "running" || entry.status === "recovering")) {
    return false;
  }
  if (!entry.lease_expires_at) {
    return false;
  }
  const expiresAt = Date.parse(entry.lease_expires_at);
  return Number.isFinite(expiresAt) && expiresAt <= Date.now();
}

function formatReviewTarget(review: ReviewRecord, locale: Locale): string {
  if (review.artifact_name) {
    const artifactFormat = review.artifact_format ? `.${review.artifact_format}` : "";
    return `${review.phase_name ?? "run"} / ${review.artifact_name}${artifactFormat}`;
  }
  if (review.phase_name) {
    return locale === "zh" ? `${review.phase_name} 阶段` : `${review.phase_name} phase`;
  }
  return locale === "zh" ? "整个 run" : "Whole run";
}

export default function App() {
  const [locale, setLocale] = useState<Locale>("zh");
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | undefined>(undefined);
  const [keyword, setKeyword] = useState("");
  const [constraints, setConstraints] = useState("");
  const [createExecutionMode, setCreateExecutionMode] = useState("manual");
  const [createTemplateId, setCreateTemplateId] = useState("react-fastapi-sqlite");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningRuntimeSmoke, setRunningRuntimeSmoke] = useState(false);
  const [runtimeSmokeError, setRuntimeSmokeError] = useState<string | null>(null);
  const [opsAttemptId, setOpsAttemptId] = useState("");
  const [opsRequestedPhase, setOpsRequestedPhase] = useState("P01");
  const [opsPriority, setOpsPriority] = useState("50");
  const [opsReason, setOpsReason] = useState("");
  const [opsPendingAction, setOpsPendingAction] = useState<string | null>(null);
  const [opsError, setOpsError] = useState<string | null>(null);
  const [opsMessage, setOpsMessage] = useState<string | null>(null);
  const [historyKeyword, setHistoryKeyword] = useState("");
  const [historyStatus, setHistoryStatus] = useState("");
  const [historyPhase, setHistoryPhase] = useState("");
  const [historyTemplateId, setHistoryTemplateId] = useState("");
  const [historyCreatedAfter, setHistoryCreatedAfter] = useState("");
  const [historyCreatedBefore, setHistoryCreatedBefore] = useState("");
  const [activeHistoryFilters, setActiveHistoryFilters] = useState<RunListFilters>({});
  const [automationMode, setAutomationMode] = useState("manual");
  const [automationApprovalPhases, setAutomationApprovalPhases] = useState<string[]>([]);
  const [automationTokenBudget, setAutomationTokenBudget] = useState("250000");
  const [automationUsdBudget, setAutomationUsdBudget] = useState("25");
  const [automationTimeoutSeconds, setAutomationTimeoutSeconds] = useState("7200");
  const [automationMaxRetryAttempts, setAutomationMaxRetryAttempts] = useState("0");
  const [automationDegradeStrategy, setAutomationDegradeStrategy] = useState("strict");
  const [selectedTemplateId, setSelectedTemplateId] = useState("react-fastapi-sqlite");
  const [templatePending, setTemplatePending] = useState(false);
  const [templateError, setTemplateError] = useState<string | null>(null);
  const [templateMessage, setTemplateMessage] = useState<string | null>(null);
  const [reviewType, setReviewType] = useState("note");
  const [reviewStatus, setReviewStatus] = useState("open");
  const [reviewAuthor, setReviewAuthor] = useState("control_plane_ui");
  const [reviewPhaseName, setReviewPhaseName] = useState("");
  const [reviewArtifactSelection, setReviewArtifactSelection] = useState("");
  const [reviewSummary, setReviewSummary] = useState("");
  const [reviewDetail, setReviewDetail] = useState("");
  const [reviewPending, setReviewPending] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewMessage, setReviewMessage] = useState<string | null>(null);
  const [automationPending, setAutomationPending] = useState(false);
  const [automationError, setAutomationError] = useState<string | null>(null);
  const [automationMessage, setAutomationMessage] = useState<string | null>(null);
  const [automationRunPending, setAutomationRunPending] = useState(false);
  const [automationRunResult, setAutomationRunResult] = useState<AutomationDriveResult | null>(null);

  const reload = (runId?: string) => {
    setLoading(true);
    loadDashboard(runId, activeHistoryFilters)
      .then((s) => {
        setSnapshot(s);
        if (!selectedRunId && s.runs.length) setSelectedRunId(s.runs[0].id);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => { reload(selectedRunId); }, [selectedRunId, activeHistoryFilters]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keyword.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      let parsed: Record<string, unknown> = {};
      if (constraints.trim()) {
        try { parsed = JSON.parse(constraints); } catch { /* ignore */ }
      }
      parsed.template_id = createTemplateId;
      const run = await createRun(keyword.trim(), parsed, { execution_mode: createExecutionMode });
      setKeyword("");
      setConstraints("");
      setCreateExecutionMode("manual");
      setCreateTemplateId("react-fastapi-sqlite");
      setSelectedRunId(run.id);
    } catch (err) {
      setCreateError(String(err));
    } finally {
      setCreating(false);
    }
  };

  const handleRuntimeSmoke = async () => {
    if (!detail) return;
    setRunningRuntimeSmoke(true);
    setRuntimeSmokeError(null);
    try {
      await runRuntimeSmoke(detail.run.id);
      reload(detail.run.id);
    } catch (err) {
      setRuntimeSmokeError(String(err));
    } finally {
      setRunningRuntimeSmoke(false);
    }
  };

  const handleApplyHistoryFilters = (e: React.FormEvent) => {
    e.preventDefault();
    setActiveHistoryFilters({
      keyword: historyKeyword.trim() || undefined,
      status: historyStatus || undefined,
      current_phase: historyPhase || undefined,
      created_after: historyCreatedAfter || undefined,
      created_before: historyCreatedBefore || undefined,
      template_id: historyTemplateId.trim() || undefined,
    });
    setSelectedRunId(undefined);
  };

  const handleResetHistoryFilters = () => {
    setHistoryKeyword("");
    setHistoryStatus("");
    setHistoryPhase("");
    setHistoryTemplateId("");
    setHistoryCreatedAfter("");
    setHistoryCreatedBefore("");
    setActiveHistoryFilters({});
    setSelectedRunId(undefined);
  };

  const detail = snapshot?.detail ?? null;
  const runs = snapshot?.runs ?? [];
  const templates = snapshot?.templates ?? [];
  const templateMap = new Map<string, TemplateDefinition>(templates.map((item) => [item.template_id, item]));
  const executionOps: RunOpsPayload | null = detail?.ops ?? null;
  const automation: AutomationSettings | null = detail?.automation ?? null;
  const artifacts = snapshot?.artifactContents ?? [];
  const artifactLookup = new Map<string, unknown>();
  artifacts.forEach((item) => {
    artifactLookup.set(artifactKey(item.artifact.phase_name, item.artifact.artifact_name), item.content);
  });

  const p02Report = asRecord(artifactLookup.get(artifactKey("P02", "source-collection-report")));
  const p02Complaints = asRecord(artifactLookup.get(artifactKey("P02", "complaint-records")));
  const p02SourceRows = asRecordArray(p02Report?.["sources"]);
  const p02ComplaintItems = asRecordArray(p02Complaints?.["items"]);
  const p02SuccessfulSources = asStringArray(p02Report?.["successful_sources"]);
  const p02FailedSources = asStringArray(p02Report?.["failed_sources"]);
  const p02RequestedSources = asStringArray(p02Complaints?.["sources_requested"]);

  const p03PainPoints = asRecord(artifactLookup.get(artifactKey("P03", "pain-points")));
  const p03Clusters = asRecordArray(p03PainPoints?.["clusters"]);
  const p03InputSummary = asRecord(p03PainPoints?.["input_summary"]);

  const p04Report = asRecord(artifactLookup.get(artifactKey("P04", "opportunity-report")));
  const p04Selected = asRecord(artifactLookup.get(artifactKey("P04", "selected-opportunity")));
  const p04Opportunities = asRecordArray(p04Report?.["opportunities"]);
  const p04SelectedOpportunity = asRecord(p04Selected?.["selected_opportunity"]);

  const p05FeatureMap = asRecord(artifactLookup.get(artifactKey("P05", "feature-map")));
  const p05Prd = asRecord(artifactLookup.get(artifactKey("P05", "prd")));
  const p05PrdDocument = asRecord(p05Prd?.["document"]);
  const p05Features = asRecordArray(p05FeatureMap?.["features"]);
  const p05CompatibilitySummary = asRecord(p05FeatureMap?.["compatibility_summary"]);

  const p06Validation = asRecord(artifactLookup.get(artifactKey("P06", "validation-report")));
  const p06Checks = asRecordArray(p06Validation?.["checks"]);
  const reviews = detail?.reviews ?? [];
  const openReviewCount = reviews.filter((item) => item.status === "open").length;
  const resolvedReviewCount = reviews.filter((item) => item.status === "resolved").length;
  const artifactScopedReviewCount = reviews.filter((item) => !!item.artifact_name).length;
  const automationAuditArtifact = [...artifacts]
    .reverse()
    .find(
      (item) =>
        item.artifact.phase_name === "P01" &&
        item.artifact.artifact_name === "automation-audit-log" &&
        item.artifact.format === "json"
    );
  const automationAuditReport = isAutomationAuditReport(automationAuditArtifact?.content)
    ? automationAuditArtifact.content
    : null;
  const automationDisplaySummary = automationRunResult?.summary ?? automationAuditReport?.summary ?? null;
  const automationDisplayDecisions = automationRunResult?.decisions ?? automationAuditReport?.decisions ?? [];

  const phaseMap = new Map<string, PhaseState>();
  detail?.phases.forEach((p) => phaseMap.set(p.phase_name, p));
  const runtimeSmokeArtifact = [...artifacts]
    .reverse()
    .find(
      (item) =>
        item.artifact.phase_name === "P07" &&
        item.artifact.artifact_name === "runtime-smoke-report" &&
        item.artifact.format === "json"
    );
  const runtimeSmokeReport = isRuntimeSmokeReport(runtimeSmokeArtifact?.content)
    ? runtimeSmokeArtifact.content
    : null;
  const runtimeSmokeState = runtimeSmokeReport?.backend.write_smoke.post_checkin_state ?? {};
  const canRunRuntimeSmoke =
    phaseMap.get("P06")?.status === "completed" ||
    phaseMap.get("P07")?.status === "completed" ||
    detail?.run.current_phase === "P07" ||
    detail?.run.status === "completed";
  const hasPhaseArtifactDashboard =
    !!p02Report ||
    !!p03PainPoints ||
    !!p04Report ||
    !!p05FeatureMap ||
    !!p06Validation ||
    !!runtimeSmokeReport;
  const attemptTimeline = executionOps?.timeline ?? [];
  const queueStatusCounts = executionOps?.queue.status_counts;
  const workerStatusCounts = executionOps?.workers.status_counts;
  const selectedAttempt =
    executionOps?.items.find((attempt) => attempt.id === opsAttemptId) ??
    executionOps?.items[executionOps.items.length - 1] ??
    null;
  const selectedTimelineEntry =
    attemptTimeline.find((entry) => entry.attempt_id === (selectedAttempt?.id ?? "")) ?? null;
  const canCancelSelected = !!selectedAttempt && !TERMINAL_ATTEMPT_STATUSES.has(selectedAttempt.status);
  const canRetrySelected = !!selectedAttempt && TERMINAL_ATTEMPT_STATUSES.has(selectedAttempt.status);
  const canRecoverSelected = isRecoverableAttempt(selectedTimelineEntry);
  const detailTemplateId =
    (detail && typeof detail.run.constraints["template_id"] === "string" ? String(detail.run.constraints["template_id"]) : null)
    ?? "react-fastapi-sqlite";
  const selectedTemplate = templateMap.get(selectedTemplateId) ?? templateMap.get(detailTemplateId) ?? null;
  const canChangeTemplate =
    !!detail &&
    (executionOps?.summary.active_attempts ?? 0) === 0;
  const activeRunCount = runs.filter((item) => !TERMINAL_ATTEMPT_STATUSES.has(item.status as "completed" | "failed" | "cancelled")).length;
  const availableTemplateCount = templates.filter((item) => item.generation_status === "available").length;
  const selectedRunHeadline = detail ? detail.run.keyword : (locale === "zh" ? "还没有选中运行" : "No run selected yet");
  const reviewArtifactOptions = detail?.artifacts.filter((artifact) =>
    !reviewPhaseName || artifact.phase_name === reviewPhaseName
  ) ?? [];

  useEffect(() => {
    if (!detail) {
      setOpsAttemptId("");
      setOpsRequestedPhase("P01");
      setOpsError(null);
      setOpsMessage(null);
      return;
    }
    const availableAttemptIds = new Set((executionOps?.items ?? []).map((attempt) => attempt.id));
    if (!opsAttemptId || !availableAttemptIds.has(opsAttemptId)) {
      setOpsAttemptId(executionOps?.summary.latest_attempt_id ?? "");
    }
    setOpsRequestedPhase(detail.run.current_phase);
    setOpsError(null);
    setOpsMessage(null);
  }, [detail?.run.id, detail?.run.current_phase, executionOps?.summary.latest_attempt_id]);

  useEffect(() => {
    const defaultTemplateId =
      templates.find((item) => item.default_selected)?.template_id ?? "react-fastapi-sqlite";
    if (!templates.length) {
      return;
    }
    if (!templates.some((item) => item.template_id === createTemplateId)) {
      setCreateTemplateId(defaultTemplateId);
    }
  }, [templates, createTemplateId]);

  useEffect(() => {
    if (!detail) {
      setSelectedTemplateId("react-fastapi-sqlite");
      setTemplateError(null);
      setTemplateMessage(null);
      return;
    }
    setSelectedTemplateId(detailTemplateId);
    setTemplateError(null);
    setTemplateMessage(null);
  }, [detail?.run.id, detailTemplateId]);

  useEffect(() => {
    if (!detail) {
      setReviewType("note");
      setReviewStatus("open");
      setReviewAuthor("control_plane_ui");
      setReviewPhaseName("");
      setReviewArtifactSelection("");
      setReviewSummary("");
      setReviewDetail("");
      setReviewError(null);
      setReviewMessage(null);
      return;
    }
    setReviewType("note");
    setReviewStatus("open");
    setReviewAuthor("control_plane_ui");
    setReviewPhaseName("");
    setReviewArtifactSelection("");
    setReviewSummary("");
    setReviewDetail("");
    setReviewError(null);
    setReviewMessage(null);
  }, [detail?.run.id]);

  useEffect(() => {
    if (!reviewArtifactSelection) {
      return;
    }
    const [phaseName] = reviewArtifactSelection.split("::");
    if (reviewPhaseName && phaseName !== reviewPhaseName) {
      setReviewArtifactSelection("");
    }
  }, [reviewPhaseName, reviewArtifactSelection]);

  useEffect(() => {
    if (!automation) {
      setAutomationMode("manual");
      setAutomationApprovalPhases([]);
      setAutomationError(null);
      setAutomationMessage(null);
      setAutomationRunResult(null);
      return;
    }
    setAutomationMode(automation.mode);
    setAutomationApprovalPhases(automation.approval_policy.required_phases);
    setAutomationTokenBudget(String(automation.guardrails.llm_token_budget));
    setAutomationUsdBudget(String(automation.guardrails.usd_budget));
    setAutomationTimeoutSeconds(String(automation.guardrails.timeout_seconds));
    setAutomationMaxRetryAttempts(String(automation.guardrails.max_retry_attempts));
    setAutomationDegradeStrategy(automation.guardrails.degrade_strategy);
    setAutomationError(null);
    setAutomationMessage(null);
    setAutomationRunResult(null);
  }, [
    detail?.run.id,
    automation?.mode,
    automation?.approval_policy.required_phases.join(","),
    automation?.guardrails.llm_token_budget,
    automation?.guardrails.usd_budget,
    automation?.guardrails.timeout_seconds,
    automation?.guardrails.max_retry_attempts,
    automation?.guardrails.degrade_strategy,
  ]);

  const handleOpsAction = async (action: "enqueue" | "cancel" | "retry" | "recover") => {
    if (!detail) {
      return;
    }
    const normalizedPriority = Number.parseInt(opsPriority, 10);
    if (!Number.isFinite(normalizedPriority)) {
      setOpsError(locale === "zh" ? "优先级必须是整数。" : "Priority must be an integer.");
      return;
    }

    setOpsPendingAction(action);
    setOpsError(null);
    setOpsMessage(null);
    try {
      if (action === "enqueue") {
        await enqueueRun(detail.run.id, {
          requested_phase: opsRequestedPhase || detail.run.current_phase,
          priority: normalizedPriority,
          metadata: { requested_by: "control_plane_ui" },
        });
        setOpsMessage(locale === "zh" ? "已创建新的排队 attempt。" : "Queued a new attempt.");
      } else if (action === "cancel") {
        if (!selectedAttempt) {
          throw new Error(locale === "zh" ? "请选择一个 attempt。" : "Select an attempt first.");
        }
        await cancelRun(detail.run.id, {
          attempt_id: selectedAttempt.id,
          cancelled_by: "control_plane_ui",
          reason: opsReason.trim() || "cancelled from control plane UI",
        });
        setOpsMessage(locale === "zh" ? "已发送取消请求。" : "Cancellation request submitted.");
      } else if (action === "retry") {
        if (!selectedAttempt) {
          throw new Error(locale === "zh" ? "请选择一个 attempt。" : "Select an attempt first.");
        }
        await retryRun(detail.run.id, {
          attempt_id: selectedAttempt.id,
          requested_phase: opsRequestedPhase || detail.run.current_phase,
          priority: normalizedPriority,
          metadata: { requested_by: "control_plane_ui" },
        });
        setOpsMessage(locale === "zh" ? "已为所选 attempt 创建 retry。" : "Created a retry attempt.");
      } else {
        if (!selectedAttempt) {
          throw new Error(locale === "zh" ? "请选择一个 attempt。" : "Select an attempt first.");
        }
        await recoverRun(detail.run.id, {
          attempt_id: selectedAttempt.id,
          recovery_reason: opsReason.trim() || "operator_requested",
        });
        setOpsMessage(locale === "zh" ? "已恢复 stale attempt。" : "Recovered the stale attempt.");
      }
      reload(detail.run.id);
    } catch (err) {
      setOpsError(err instanceof Error ? err.message : String(err));
    } finally {
      setOpsPendingAction(null);
    }
  };

  const toggleAutomationApprovalPhase = (phase: string) => {
    setAutomationApprovalPhases((current) =>
      current.includes(phase) ? current.filter((item) => item !== phase) : [...current, phase]
    );
  };

  const handleSaveAutomationPolicy = async () => {
    if (!detail) {
      return;
    }
    const llmTokenBudget = Number.parseInt(automationTokenBudget, 10);
    const usdBudget = Number.parseFloat(automationUsdBudget);
    const timeoutSeconds = Number.parseInt(automationTimeoutSeconds, 10);
    const maxRetryAttempts = Number.parseInt(automationMaxRetryAttempts, 10);
    if (!Number.isFinite(llmTokenBudget) || llmTokenBudget <= 0) {
      setAutomationError(locale === "zh" ? "Token 预算必须是正整数。" : "Token budget must be a positive integer.");
      return;
    }
    if (!Number.isFinite(usdBudget) || usdBudget <= 0) {
      setAutomationError(locale === "zh" ? "USD 预算必须是正数。" : "USD budget must be a positive number.");
      return;
    }
    if (!Number.isFinite(timeoutSeconds) || timeoutSeconds <= 0) {
      setAutomationError(locale === "zh" ? "超时必须是正整数秒。" : "Timeout must be a positive integer in seconds.");
      return;
    }
    if (!Number.isFinite(maxRetryAttempts) || maxRetryAttempts < 0) {
      setAutomationError(locale === "zh" ? "最大重试次数必须是非负整数。" : "Max retry attempts must be a non-negative integer.");
      return;
    }
    setAutomationPending(true);
    setAutomationError(null);
    setAutomationMessage(null);
    try {
      await updateAutomationPolicy(detail.run.id, {
        execution_mode: automationMode,
        required_approval_phases: automationApprovalPhases,
        guardrails: {
          llm_token_budget: llmTokenBudget,
          usd_budget: usdBudget,
          timeout_seconds: timeoutSeconds,
          max_retry_attempts: maxRetryAttempts,
          degrade_strategy: automationDegradeStrategy,
        },
        updated_by: "control_plane_ui",
      });
      setAutomationMessage(
        locale === "zh" ? "执行模式与审批策略已更新。" : "Execution mode and approval policy updated."
      );
      reload(detail.run.id);
    } catch (err) {
      setAutomationError(err instanceof Error ? err.message : String(err));
    } finally {
      setAutomationPending(false);
    }
  };

  const handleSaveTemplateSelection = async () => {
    if (!detail) {
      return;
    }
    setTemplatePending(true);
    setTemplateError(null);
    setTemplateMessage(null);
    try {
      const result = await updateRunTemplate(detail.run.id, {
        template_id: selectedTemplateId,
        updated_by: "control_plane_ui",
      });
      setTemplateMessage(
        result.changed
          ? (locale === "zh" ? "模板选择已更新。" : "Template selection updated.")
          : (locale === "zh" ? "模板未变化。" : "Template unchanged.")
      );
      reload(detail.run.id);
    } catch (err) {
      setTemplateError(err instanceof Error ? err.message : String(err));
    } finally {
      setTemplatePending(false);
    }
  };

  const handleCreateReview = async () => {
    if (!detail) {
      return;
    }
    if (!reviewSummary.trim()) {
      setReviewError(locale === "zh" ? "审阅摘要不能为空。" : "Review summary cannot be empty.");
      return;
    }
    const [artifactPhaseName, artifactName, artifactFormat] = reviewArtifactSelection.split("::");
    const effectivePhaseName = artifactName ? artifactPhaseName : reviewPhaseName;
    setReviewPending(true);
    setReviewError(null);
    setReviewMessage(null);
    try {
      await createRunReview(detail.run.id, {
        review_type: reviewType,
        status: reviewStatus,
        summary: reviewSummary.trim(),
        detail: reviewDetail.trim(),
        author: reviewAuthor.trim() || "control_plane_ui",
        phase_name: effectivePhaseName || undefined,
        artifact_name: artifactName || undefined,
        artifact_format: artifactFormat || undefined,
      });
      setReviewMessage(locale === "zh" ? "已写入 review log。" : "Review log entry added.");
      setReviewSummary("");
      setReviewDetail("");
      setReviewArtifactSelection("");
      reload(detail.run.id);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : String(err));
    } finally {
      setReviewPending(false);
    }
  };

  const handleRunAutomation = async () => {
    if (!detail) {
      return;
    }
    setAutomationRunPending(true);
    setAutomationError(null);
    setAutomationMessage(null);
    try {
      const result = await automationDriveRun(detail.run.id, { max_steps: 10 });
      setAutomationRunResult(result);
      setAutomationMessage(
        locale === "zh" ? "已执行一次 automation coordinator。" : "Automation coordinator executed."
      );
      reload(detail.run.id);
    } catch (err) {
      setAutomationError(err instanceof Error ? err.message : String(err));
    } finally {
      setAutomationRunPending(false);
    }
  };

  return (
    <div className="shell">
      {/* ── Masthead ── */}
      <div className="masthead">
        <div>
          <p className="eyebrow">{locale === "zh" ? "需求工坊 / Control Plane" : "Need Workshop / Control Plane"}</p>
          <h1>NeedForge</h1>
          <p className="lede">
            {locale === "zh"
              ? "不是聊天式的随手生成，而是一条把关键词、证据、判断、PRD 和可运行模板串起来的产品工坊流水线。"
              : "Not freeform one-shot generation. This is a product workshop pipeline that threads keyword, evidence, judgment, PRD, and runnable templates together."}
          </p>
          <div className="hero-sequence">
            <span className="sequence-chip">keyword</span>
            <span className="sequence-arrow">→</span>
            <span className="sequence-chip">evidence pack</span>
            <span className="sequence-arrow">→</span>
            <span className="sequence-chip">needs decision</span>
            <span className="sequence-arrow">→</span>
            <span className="sequence-chip">PRD / feature map</span>
            <span className="sequence-arrow">→</span>
            <span className="sequence-chip">runnable scaffold</span>
          </div>
        </div>
        <div className="header-actions">
          {snapshot?.usingMock && (
            <span className="badge badge-warn">
              {locale === "zh" ? "演示模式" : "Demo mode"}
            </span>
          )}
          <div className="locale-switch">
            <button
              className={`locale-button${locale === "en" ? " locale-button-active" : ""}`}
              onClick={() => setLocale("en")}
            >EN</button>
            <button
              className={`locale-button${locale === "zh" ? " locale-button-active" : ""}`}
              onClick={() => setLocale("zh")}
            >中</button>
          </div>
          <button className="btn btn-ghost" onClick={() => reload(selectedRunId)}>
            {locale === "zh" ? "刷新" : "Refresh"}
          </button>
        </div>
      </div>

      <div className="workshop-overview">
        <div className="panel function-panel function-panel-wide">
          <div className="panel-inline-header">
            <div>
              <small className="panel-kicker">{locale === "zh" ? "功能工坊" : "Functional Workshop"}</small>
              <h3>{locale === "zh" ? "把文档里的“功能感”映射回当前 NeedForge 流水线" : "Map the old product feel back onto the current NeedForge pipeline"}</h3>
            </div>
            <span className="tag">
              {locale === "zh" ? `当前聚焦 ${selectedRunHeadline}` : `Focused on ${selectedRunHeadline}`}
            </span>
          </div>
          <div className="workbench-stats">
            <div className="workbench-stat">
              <strong>{runs.length}</strong>
              <span>{locale === "zh" ? "累计工单" : "Runs"}</span>
            </div>
            <div className="workbench-stat">
              <strong>{activeRunCount}</strong>
              <span>{locale === "zh" ? "活跃运行" : "Active Runs"}</span>
            </div>
            <div className="workbench-stat">
              <strong>{availableTemplateCount}</strong>
              <span>{locale === "zh" ? "可生成模板" : "Runnable Templates"}</span>
            </div>
            <div className="workbench-stat">
              <strong>{WORKBENCH_MODULES.length}</strong>
              <span>{locale === "zh" ? "功能引擎" : "Engines"}</span>
            </div>
          </div>
          <div className="engine-grid">
            {WORKBENCH_MODULES.map((item) => (
              <article className="engine-card" key={item.key}>
                <div className="engine-head">
                  <span className="engine-phase">{item.phase}</span>
                  <span className="engine-tool">{t(item.tool, locale)}</span>
                </div>
                <strong className="engine-title">{t(item.title, locale)}</strong>
                <p className="engine-body">{t(item.body, locale)}</p>
                <code className="engine-artifact">{item.artifact}</code>
              </article>
            ))}
          </div>
        </div>

        <div className="panel function-panel">
          <div className="panel-inline-header">
            <div>
              <small className="panel-kicker">{locale === "zh" ? "标准产物" : "Output Contracts"}</small>
              <h3>{locale === "zh" ? "当前控制台交付的不是一句回答，而是一组可回看的工件" : "The control plane emits inspectable artifacts, not a one-line answer"}</h3>
            </div>
          </div>
          <div className="contract-chip-row">
            {OUTPUT_CONTRACTS.map((item) => (
              <span className="contract-chip" key={item}>{item}</span>
            ))}
          </div>
          <p className="function-footnote">
            {locale === "zh"
              ? "这也是当前路线和早期插件设想的根本区别：NeedForge 把每一步都显式落盘、可筛选、可重放、可验证。"
              : "This is the core difference from the old plugin-shaped idea: NeedForge persists each step as something filterable, replayable, and reviewable."}
          </p>
        </div>
      </div>

      {/* ── Create run form ── */}
      <div className="panel" style={{ marginBottom: 24 }}>
        <div className="panel-inline-header" style={{ marginBottom: 16 }}>
          <div>
            <small className="panel-kicker">{locale === "zh" ? "工单入口" : "Run Intake"}</small>
            <h3>{locale === "zh" ? "发起一条新的产品工单" : "Start a new product work order"}</h3>
          </div>
          <span className="tag">{locale === "zh" ? "Keyword → Evidence → Scope" : "Keyword → Evidence → Scope"}</span>
        </div>
        <form onSubmit={handleCreate} className="create-form">
          <input
            className="input"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            placeholder={locale === "zh" ? "关键词，例如 habit tracker" : "Keyword, e.g. habit tracker"}
          />
          <input
            className="input"
            value={constraints}
            onChange={(e) => setConstraints(e.target.value)}
            placeholder={locale === "zh" ? '可选约束 JSON，例如 {"audience":"solo builders"}' : 'Optional constraints JSON, e.g. {"audience":"solo builders"}'}
          />
          <select
            className="input"
            value={createTemplateId}
            onChange={(e) => setCreateTemplateId(e.target.value)}
          >
            {templates.map((template) => (
              <option key={template.template_id} value={template.template_id}>
                {`${t(template.name_localized, locale)} · ${t(
                  TEMPLATE_GENERATION_STATUS_LABEL[template.generation_status] ?? { en: template.generation_status, zh: template.generation_status },
                  locale
                )}`}
              </option>
            ))}
          </select>
          <select
            className="input"
            value={createExecutionMode}
            onChange={(e) => setCreateExecutionMode(e.target.value)}
          >
            {Object.entries(EXECUTION_MODE_LABEL).map(([mode, label]) => (
              <option key={mode} value={mode}>
                {t(label, locale)}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" type="submit" disabled={creating || !keyword.trim()}>
            {creating
              ? (locale === "zh" ? "创建中…" : "Creating…")
              : (locale === "zh" ? "创建 Run" : "Create Run")}
          </button>
        </form>
        {createError && <p className="error-text">{createError}</p>}
      </div>

      {loading ? (
        <p className="empty-state">{locale === "zh" ? "加载中…" : "Loading…"}</p>
      ) : (
        <div className="content-grid">
          {/* ── Run list ── */}
          <div className="panel">
            <div className="panel-inline-header">
              <h3>{locale === "zh" ? "运行历史" : "Run History"}</h3>
              <span className="tag">
                {locale === "zh" ? `当前 ${runs.length} 条` : `${runs.length} items`}
              </span>
            </div>
            <form className="history-filter-form" onSubmit={handleApplyHistoryFilters}>
              <input
                className="input"
                value={historyKeyword}
                onChange={(e) => setHistoryKeyword(e.target.value)}
                placeholder={locale === "zh" ? "关键词筛选" : "Filter by keyword"}
              />
              <select className="input" value={historyStatus} onChange={(e) => setHistoryStatus(e.target.value)}>
                <option value="">{locale === "zh" ? "全部状态" : "All status"}</option>
                {["pending", "queued", "running", "completed", "failed", "cancelled"].map((status) => (
                  <option key={status} value={status}>
                    {t(STATUS_LABEL[status] ?? { en: status, zh: status }, locale)}
                  </option>
                ))}
              </select>
              <select className="input" value={historyPhase} onChange={(e) => setHistoryPhase(e.target.value)}>
                <option value="">{locale === "zh" ? "全部 Phase" : "All phases"}</option>
                {PHASES.map((phase) => (
                  <option key={phase} value={phase}>
                    {phase}
                  </option>
                ))}
              </select>
              <select className="input" value={historyTemplateId} onChange={(e) => setHistoryTemplateId(e.target.value)}>
                <option value="">{locale === "zh" ? "全部模板" : "All templates"}</option>
                {templates.map((template) => (
                  <option key={template.template_id} value={template.template_id}>
                    {t(template.name_localized, locale)}
                  </option>
                ))}
              </select>
              <input
                className="input"
                type="date"
                value={historyCreatedAfter}
                onChange={(e) => setHistoryCreatedAfter(e.target.value)}
              />
              <input
                className="input"
                type="date"
                value={historyCreatedBefore}
                onChange={(e) => setHistoryCreatedBefore(e.target.value)}
              />
              <div className="history-filter-actions">
                <button className="btn btn-primary" type="submit">
                  {locale === "zh" ? "应用筛选" : "Apply"}
                </button>
                <button className="btn btn-ghost" type="button" onClick={handleResetHistoryFilters}>
                  {locale === "zh" ? "重置" : "Reset"}
                </button>
              </div>
            </form>
            {runs.length === 0 ? (
              <p className="empty-state">
                {locale === "zh" ? "暂无运行记录" : "No runs yet"}
              </p>
            ) : (
              <ul className="run-list">
                {runs.map((run: RunListItem) => (
                  <li
                    key={run.id}
                    className={`run-item${run.id === (detail?.run.id) ? " run-item-active" : ""}`}
                    onClick={() => setSelectedRunId(run.id)}
                  >
                    <div className="run-item-keyword">{run.keyword}</div>
                    <div className="run-item-meta">
                      <span className={`status-badge status-${run.status}`}>
                        {t(STATUS_LABEL[run.status] ?? { en: run.status, zh: run.status }, locale)}
                      </span>
                      <span className="run-item-phase">{run.current_phase}</span>
                    </div>
                    <div className="tag-row run-item-tags">
                      <span className="tag">
                        {locale === "zh" ? `模板 ${run.template_id}` : `Template ${run.template_id}`}
                      </span>
                      <span className="tag">
                        {locale === "zh"
                          ? `模式 ${t(EXECUTION_MODE_LABEL[run.automation.mode] ?? { en: run.automation.mode, zh: run.automation.mode }, locale)}`
                          : `Mode ${t(EXECUTION_MODE_LABEL[run.automation.mode] ?? { en: run.automation.mode, zh: run.automation.mode }, locale)}`}
                      </span>
                      {run.latest_attempt && (
                        <span className="tag">
                          {locale === "zh"
                            ? `尝试 #${run.latest_attempt.attempt_number} · ${t(STATUS_LABEL[run.latest_attempt.status] ?? { en: run.latest_attempt.status, zh: run.latest_attempt.status }, locale)}`
                            : `Attempt #${run.latest_attempt.attempt_number} · ${t(STATUS_LABEL[run.latest_attempt.status] ?? { en: run.latest_attempt.status, zh: run.latest_attempt.status }, locale)}`}
                        </span>
                      )}
                      {run.ops.queue_depth > 0 && (
                        <span className="tag">
                          {locale === "zh" ? `队列 ${run.ops.queue_depth}` : `Queue ${run.ops.queue_depth}`}
                        </span>
                      )}
                    </div>
                    <div className="run-item-date">{formatTimestamp(run.created_at)}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* ── Run detail ── */}
          {detail && (
            <div>
              {/* Phase progress */}
              <div className="panel" style={{ marginBottom: 16 }}>
                <div className="panel-inline-header" style={{ marginBottom: 16 }}>
                  <div>
                    <small className="panel-kicker">{locale === "zh" ? "工坊流水线" : "Workshop Pipeline"}</small>
                    <h3>{locale === "zh" ? "阶段进度" : "Phase Progress"}</h3>
                  </div>
                </div>
                <div className="phase-stat-grid">
                  {PHASES.map((p) => {
                    const phase = phaseMap.get(p);
                    const status = phase?.status ?? "pending";
                    return (
                      <div key={p} className={`phase-card phase-card-${status}`}>
                        <div className="phase-card-name">{p}</div>
                        <div className="phase-card-label">
                          {t(PHASE_LABEL[p], locale)}
                        </div>
                        <div className="phase-card-engine">
                          {t(PHASE_ENGINE_LABEL[p] ?? { en: p, zh: p }, locale)}
                        </div>
                        <div className={`status-badge status-${status}`}>
                          {t(STATUS_LABEL[status] ?? { en: status, zh: status }, locale)}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Metric strip */}
              <div className="panel" style={{ marginBottom: 16 }}>
                <div className="metric-strip">
                  <div className="metric">
                    <div className="metric-value">{detail.artifacts.length}</div>
                    <div className="metric-label">{locale === "zh" ? "产物" : "Artifacts"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{detail.evidences.length}</div>
                    <div className="metric-label">{locale === "zh" ? "证据" : "Evidences"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{detail.decisions.length}</div>
                    <div className="metric-label">{locale === "zh" ? "决策" : "Decisions"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{detail.events.length}</div>
                    <div className="metric-label">{locale === "zh" ? "事件" : "Events"}</div>
                  </div>
                </div>
              </div>

              <div className="panel" style={{ marginBottom: 16 }}>
                <div className="panel-inline-header">
                  <h3>{locale === "zh" ? "协作与审阅日志" : "Collaboration Review Log"}</h3>
                  <span className="tag">
                    {locale === "zh" ? `${reviews.length} 条记录` : `${reviews.length} entries`}
                  </span>
                </div>
                <div className="metric-strip" style={{ marginBottom: 16 }}>
                  <div className="metric">
                    <div className="metric-value">{reviews.length}</div>
                    <div className="metric-label">{locale === "zh" ? "总记录" : "Total Entries"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{openReviewCount}</div>
                    <div className="metric-label">{locale === "zh" ? "待处理" : "Open"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{resolvedReviewCount}</div>
                    <div className="metric-label">{locale === "zh" ? "已解决" : "Resolved"}</div>
                  </div>
                  <div className="metric">
                    <div className="metric-value">{artifactScopedReviewCount}</div>
                    <div className="metric-label">{locale === "zh" ? "指向产物" : "Artifact Scoped"}</div>
                  </div>
                </div>
                <div className="ops-form-grid">
                  <label className="ops-control-block">
                    <span>{locale === "zh" ? "类型" : "Type"}</span>
                    <select className="input" value={reviewType} onChange={(e) => setReviewType(e.target.value)}>
                      {Object.keys(REVIEW_TYPE_LABEL).map((value) => (
                        <option key={value} value={value}>
                          {t(REVIEW_TYPE_LABEL[value], locale)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="ops-control-block">
                    <span>{locale === "zh" ? "状态" : "Status"}</span>
                    <select className="input" value={reviewStatus} onChange={(e) => setReviewStatus(e.target.value)}>
                      {["open", "resolved"].map((value) => (
                        <option key={value} value={value}>
                          {t(STATUS_LABEL[value], locale)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="ops-control-block">
                    <span>{locale === "zh" ? "作者" : "Author"}</span>
                    <input className="input" value={reviewAuthor} onChange={(e) => setReviewAuthor(e.target.value)} />
                  </label>
                  <label className="ops-control-block">
                    <span>{locale === "zh" ? "Phase" : "Phase"}</span>
                    <select className="input" value={reviewPhaseName} onChange={(e) => setReviewPhaseName(e.target.value)}>
                      <option value="">{locale === "zh" ? "整个 run" : "Whole run"}</option>
                      {PHASES.map((phase) => (
                        <option key={phase} value={phase}>
                          {phase}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="ops-control-block">
                    <span>{locale === "zh" ? "产物" : "Artifact"}</span>
                    <select
                      className="input"
                      value={reviewArtifactSelection}
                      onChange={(e) => {
                        setReviewArtifactSelection(e.target.value);
                        if (e.target.value) {
                          const [phaseName] = e.target.value.split("::");
                          setReviewPhaseName(phaseName || "");
                        }
                      }}
                    >
                      <option value="">{locale === "zh" ? "不绑定具体产物" : "No artifact binding"}</option>
                      {reviewArtifactOptions.map((artifact) => (
                        <option
                          key={artifact.id}
                          value={`${artifact.phase_name}::${artifact.artifact_name}::${artifact.format}`}
                        >
                          {`${artifact.phase_name} / ${artifact.artifact_name}.${artifact.format}`}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="ops-form-grid" style={{ marginTop: 12 }}>
                  <label className="ops-control-block ops-control-block-full">
                    <span>{locale === "zh" ? "摘要" : "Summary"}</span>
                    <input className="input" value={reviewSummary} onChange={(e) => setReviewSummary(e.target.value)} />
                  </label>
                  <label className="ops-control-block ops-control-block-full">
                    <span>{locale === "zh" ? "详细说明" : "Detail"}</span>
                    <textarea
                      className="input textarea"
                      value={reviewDetail}
                      onChange={(e) => setReviewDetail(e.target.value)}
                      rows={3}
                    />
                  </label>
                </div>
                <div className="ops-action-bar">
                  <button className="btn btn-primary" type="button" onClick={handleCreateReview} disabled={reviewPending}>
                    {reviewPending ? (locale === "zh" ? "写入中…" : "Saving…") : (locale === "zh" ? "写入审阅记录" : "Add Review Entry")}
                  </button>
                </div>
                {reviewMessage && <p className="success-text">{reviewMessage}</p>}
                {reviewError && <p className="error-text">{reviewError}</p>}
                {reviews.length === 0 ? (
                  <p className="empty-state">
                    {locale === "zh" ? "还没有 review log，可以先对当前 run 或某个 artifact 留下问题、风险或审批意见。" : "No review entries yet. Start by attaching a note, risk, question, or approval to this run or one of its artifacts."}
                  </p>
                ) : (
                  <div className="review-list">
                    {reviews.map((review) => (
                      <article key={review.id} className="review-item">
                        <div className="panel-inline-header">
                          <strong>{review.summary}</strong>
                          <div className="tag-row">
                            <span className="tag">{t(REVIEW_TYPE_LABEL[review.review_type] ?? { en: review.review_type, zh: review.review_type }, locale)}</span>
                            <span className="tag">{t(STATUS_LABEL[review.status] ?? { en: review.status, zh: review.status }, locale)}</span>
                          </div>
                        </div>
                        <div className="tag-row" style={{ marginBottom: 8 }}>
                          <span className="tag">
                            {locale === "zh" ? `作者 ${review.author}` : `Author ${review.author}`}
                          </span>
                          <span className="tag">
                            {locale === "zh" ? `目标 ${formatReviewTarget(review, locale)}` : `Target ${formatReviewTarget(review, locale)}`}
                          </span>
                          <span className="tag">{formatTimestamp(review.created_at)}</span>
                        </div>
                        {review.detail && <p className="review-detail">{review.detail}</p>}
                      </article>
                    ))}
                  </div>
                )}
              </div>

              {selectedTemplate && (
                <div className="panel" style={{ marginBottom: 16 }}>
                  <div className="panel-inline-header">
                    <h3>{locale === "zh" ? "模板选择" : "Template Selection"}</h3>
                    <span className="tag">
                      {t(
                        TEMPLATE_GENERATION_STATUS_LABEL[selectedTemplate.generation_status] ?? {
                          en: selectedTemplate.generation_status,
                          zh: selectedTemplate.generation_status,
                        },
                        locale,
                      )}
                    </span>
                  </div>
                  <div className="metric-strip" style={{ marginBottom: 16 }}>
                    <div className="metric">
                      <div className="metric-value">{t(selectedTemplate.name_localized, locale)}</div>
                      <div className="metric-label">{locale === "zh" ? "当前模板" : "Current Template"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">
                        {t(
                          TEMPLATE_LIFECYCLE_LABEL[selectedTemplate.lifecycle] ?? {
                            en: selectedTemplate.lifecycle,
                            zh: selectedTemplate.lifecycle,
                          },
                          locale,
                        )}
                      </div>
                      <div className="metric-label">{locale === "zh" ? "生命周期" : "Lifecycle"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{selectedTemplate.capability_summary.supported}</div>
                      <div className="metric-label">{locale === "zh" ? "已支持能力" : "Supported Capabilities"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{selectedTemplate.capability_summary.planned}</div>
                      <div className="metric-label">{locale === "zh" ? "规划能力" : "Planned Capabilities"}</div>
                    </div>
                  </div>
                  <div className="ops-form-grid">
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "模板" : "Template"}</span>
                      <select
                        className="input"
                        value={selectedTemplateId}
                        onChange={(e) => setSelectedTemplateId(e.target.value)}
                        disabled={templatePending}
                      >
                        {templates.map((template) => (
                          <option key={template.template_id} value={template.template_id}>
                            {`${t(template.name_localized, locale)} · ${t(
                              TEMPLATE_GENERATION_STATUS_LABEL[template.generation_status] ?? {
                                en: template.generation_status,
                                zh: template.generation_status,
                              },
                              locale,
                            )}`}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="ops-control-block">
                      <span>{locale === "zh" ? "前端栈" : "Frontend Stack"}</span>
                      <div className="input" style={{ display: "flex", alignItems: "center" }}>
                        {selectedTemplate.frontend_stack}
                      </div>
                    </div>
                    <div className="ops-control-block">
                      <span>{locale === "zh" ? "后端栈" : "Backend Stack"}</span>
                      <div className="input" style={{ display: "flex", alignItems: "center" }}>
                        {selectedTemplate.backend_stack}
                      </div>
                    </div>
                    <div className="ops-control-block">
                      <span>{locale === "zh" ? "数据存储" : "Datastore"}</span>
                      <div className="input" style={{ display: "flex", alignItems: "center" }}>
                        {selectedTemplate.datastore}
                      </div>
                    </div>
                  </div>
                  <div className="tag-row" style={{ marginBottom: 12 }}>
                    <span className="tag">
                      {locale === "zh"
                        ? `规划中能力 ${selectedTemplate.capability_summary.planned}`
                        : `Planned ${selectedTemplate.capability_summary.planned}`}
                    </span>
                    <span className="tag">
                      {locale === "zh"
                        ? `未支持能力 ${selectedTemplate.capability_summary.unsupported}`
                        : `Unsupported ${selectedTemplate.capability_summary.unsupported}`}
                    </span>
                    {!canChangeTemplate && (
                      <span className="tag">
                        {locale === "zh"
                          ? "P05 之后或存在活跃 attempt 时禁止切换"
                          : "Template switching requires a safe rollback to P05 or waits for active attempts to finish"}
                      </span>
                    )}
                  </div>
                  <div className="history-filter-actions">
                    <button
                      className="btn btn-primary"
                      type="button"
                      onClick={handleSaveTemplateSelection}
                      disabled={templatePending || !canChangeTemplate}
                    >
                      {templatePending
                        ? (locale === "zh" ? "更新中…" : "Updating…")
                        : (locale === "zh" ? "更新模板" : "Update Template")}
                    </button>
                  </div>
                  {templateMessage && <p className="success-text">{templateMessage}</p>}
                  {templateError && <p className="error-text">{templateError}</p>}
                </div>
              )}

              {automation && (
                <div className="panel" style={{ marginBottom: 16 }}>
                  <div className="panel-inline-header">
                    <h3>{locale === "zh" ? "执行模式与审批策略" : "Execution Mode and Approval Policy"}</h3>
                    <span className="tag">
                      {t(EXECUTION_MODE_LABEL[automation.mode] ?? { en: automation.mode, zh: automation.mode }, locale)}
                    </span>
                  </div>
                  <div className="metric-strip" style={{ marginBottom: 16 }}>
                    <div className="metric">
                      <div className="metric-value">
                        {t(EXECUTION_MODE_LABEL[automation.mode] ?? { en: automation.mode, zh: automation.mode }, locale)}
                      </div>
                      <div className="metric-label">{locale === "zh" ? "当前模式" : "Current Mode"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{automation.approval_policy.required_phases.length}</div>
                      <div className="metric-label">{locale === "zh" ? "审批 Phase" : "Approval Phases"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">
                        {automation.current_phase_requires_approval
                          ? (locale === "zh" ? "需要" : "Yes")
                          : (locale === "zh" ? "无需" : "No")}
                      </div>
                      <div className="metric-label">{locale === "zh" ? "当前 Phase 审批" : "Current Phase Approval"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{automation.guardrails.max_retry_attempts}</div>
                      <div className="metric-label">{locale === "zh" ? "最大重试" : "Max Retries"}</div>
                    </div>
                  </div>
                  <div className="ops-form-grid">
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "执行模式" : "Execution Mode"}</span>
                      <select
                        className="input"
                        value={automationMode}
                        onChange={(e) => setAutomationMode(e.target.value)}
                      >
                        {automation.available_modes.map((mode) => (
                          <option key={mode} value={mode}>
                            {t(EXECUTION_MODE_LABEL[mode] ?? { en: mode, zh: mode }, locale)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "Token 预算" : "Token Budget"}</span>
                      <input
                        className="input"
                        value={automationTokenBudget}
                        onChange={(e) => setAutomationTokenBudget(e.target.value)}
                      />
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "USD 预算" : "USD Budget"}</span>
                      <input
                        className="input"
                        value={automationUsdBudget}
                        onChange={(e) => setAutomationUsdBudget(e.target.value)}
                      />
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "超时秒数" : "Timeout Seconds"}</span>
                      <input
                        className="input"
                        value={automationTimeoutSeconds}
                        onChange={(e) => setAutomationTimeoutSeconds(e.target.value)}
                      />
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "最大重试次数" : "Max Retry Attempts"}</span>
                      <input
                        className="input"
                        value={automationMaxRetryAttempts}
                        onChange={(e) => setAutomationMaxRetryAttempts(e.target.value)}
                      />
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "降级策略" : "Degrade Strategy"}</span>
                      <select
                        className="input"
                        value={automationDegradeStrategy}
                        onChange={(e) => setAutomationDegradeStrategy(e.target.value)}
                      >
                        {automation.guardrails.available_degrade_strategies.map((strategy) => (
                          <option key={strategy} value={strategy}>
                            {strategy}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <div className="automation-phase-grid">
                    {APPROVAL_PHASES.map((phase) => (
                      <label key={phase} className="automation-phase-option">
                        <input
                          type="checkbox"
                          checked={automationApprovalPhases.includes(phase)}
                          onChange={() => toggleAutomationApprovalPhase(phase)}
                        />
                        <span>{phase}</span>
                      </label>
                    ))}
                  </div>
                  <p className="ops-help">
                    {locale === "zh"
                      ? "被勾选的 Phase 需要人工审批；下方 guardrails 会作为后续 mode-aware execution 的预算、超时、重试和降级契约。"
                      : "Checked phases require approval; the guardrails below define the future budget, timeout, retry, and degrade contract for mode-aware execution."}
                  </p>
                  <div className="ops-action-bar">
                    <button
                      className="btn btn-ghost"
                      onClick={handleRunAutomation}
                      disabled={automationRunPending}
                    >
                      {automationRunPending
                        ? (locale === "zh" ? "推进中…" : "Driving…")
                        : (locale === "zh" ? "Run Automation" : "Run Automation")}
                    </button>
                    <button
                      className="btn btn-primary"
                      onClick={handleSaveAutomationPolicy}
                      disabled={automationPending}
                    >
                      {automationPending
                        ? (locale === "zh" ? "保存中…" : "Saving…")
                        : (locale === "zh" ? "保存策略" : "Save Policy")}
                    </button>
                    <span className="tag">
                      {locale === "zh"
                        ? `当前需审批: ${formatList(automationApprovalPhases, "无")}`
                        : `Current approvals: ${formatList(automationApprovalPhases)}`}
                    </span>
                    <span className="tag">
                      {locale === "zh"
                        ? `降级策略: ${automationDegradeStrategy}`
                        : `Degrade: ${automationDegradeStrategy}`}
                    </span>
                  </div>
                  {automationDisplaySummary && (
                    <div className="automation-result-card">
                      <div className="panel-inline-header">
                        <strong>
                          {locale === "zh"
                            ? `本次结果: ${t(AUTOMATION_DECISION_LABEL[automationDisplaySummary.overall_action] ?? { en: automationDisplaySummary.overall_action, zh: automationDisplaySummary.overall_action }, locale)}`
                            : `Last result: ${t(AUTOMATION_DECISION_LABEL[automationDisplaySummary.overall_action] ?? { en: automationDisplaySummary.overall_action, zh: automationDisplaySummary.overall_action }, locale)}`}
                        </strong>
                        <span className="tag">
                          {locale === "zh"
                            ? `执行步数 ${automationDisplaySummary.executed_steps}`
                            : `Steps ${automationDisplaySummary.executed_steps}`}
                        </span>
                      </div>
                      <div className="tag-row" style={{ marginBottom: 10 }}>
                        {automationAuditReport?.generated_at && (
                          <span className="tag">
                            {locale === "zh"
                              ? `最近审计: ${formatTimestamp(automationAuditReport.generated_at)}`
                              : `Audit: ${formatTimestamp(automationAuditReport.generated_at)}`}
                          </span>
                        )}
                        <span className="tag">
                          {locale === "zh"
                            ? `最终状态: ${automationDisplaySummary.final_phase} / ${automationDisplaySummary.final_status}`
                            : `Final: ${automationDisplaySummary.final_phase} / ${automationDisplaySummary.final_status}`}
                        </span>
                        {automationAuditReport && (
                          <span className="tag">
                            {locale === "zh"
                              ? `决策数: ${automationDisplayDecisions.length}`
                              : `Decisions: ${automationDisplayDecisions.length}`}
                          </span>
                        )}
                      </div>
                      <p className="ops-help" style={{ marginBottom: 10 }}>
                        {automationDisplaySummary.reason}
                      </p>
                      <div className="automation-decision-list">
                        {automationDisplayDecisions.map((decision, index) => (
                          <div
                            key={`${decision.step_index ?? index}-${decision.phase}-${decision.action}`}
                            className="automation-decision-item"
                          >
                            <div className="panel-inline-header">
                              <strong>
                                {decision.step_index ? `${decision.step_index}. ` : ""}
                                {decision.phase} · {decision.action}
                              </strong>
                              <span className={`status-badge status-${decision.status}`}>
                                {t(
                                  AUTOMATION_DECISION_LABEL[decision.status] ?? { en: decision.status, zh: decision.status },
                                  locale
                                )}
                              </span>
                            </div>
                            <p>{decision.reason}</p>
                            {(decision.artifact_names?.length || decision.degradation) && (
                              <div className="tag-row" style={{ marginBottom: 6 }}>
                                {decision.artifact_names?.length ? (
                                  <span className="tag">
                                    {locale === "zh"
                                      ? `产物: ${formatList(decision.artifact_names, "无")}`
                                      : `Artifacts: ${formatList(decision.artifact_names)}`}
                                  </span>
                                ) : null}
                                {decision.degradation ? (
                                  <span className="tag">
                                    {locale === "zh"
                                      ? `降级: ${String(decision.degradation.from_mode ?? "n/a")} -> ${String(decision.degradation.to_mode ?? "n/a")}`
                                      : `Degraded: ${String(decision.degradation.from_mode ?? "n/a")} -> ${String(decision.degradation.to_mode ?? "n/a")}`}
                                  </span>
                                ) : null}
                              </div>
                            )}
                            {decision.current_phase_before && decision.current_phase_after && (
                              <small>
                                {locale === "zh"
                                  ? `运行态: ${decision.current_phase_before}/${decision.run_status_before ?? "n/a"} -> ${decision.current_phase_after}/${decision.run_status_after ?? "n/a"}`
                                  : `Run state: ${decision.current_phase_before}/${decision.run_status_before ?? "n/a"} -> ${decision.current_phase_after}/${decision.run_status_after ?? "n/a"}`}
                              </small>
                            )}
                            {decision.degradation?.reason && (
                              <small style={{ display: "block", marginTop: 6 }}>
                                {decision.degradation.reason}
                              </small>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {automationMessage && <p className="success-text">{automationMessage}</p>}
                  {automationError && <p className="error-text">{automationError}</p>}
                </div>
              )}

              {executionOps && (
                <div className="panel" style={{ marginBottom: 16 }}>
                  <h3 style={{ marginBottom: 16 }}>
                    {locale === "zh" ? "执行历史与运维视图" : "Execution History and Ops"}
                  </h3>
                  <div className="metric-strip" style={{ marginBottom: 16 }}>
                    <div className="metric">
                      <div className="metric-value">{executionOps.summary.total_attempts}</div>
                      <div className="metric-label">{locale === "zh" ? "总尝试数" : "Attempts"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{executionOps.summary.active_attempts}</div>
                      <div className="metric-label">{locale === "zh" ? "活动尝试" : "Active Attempts"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{executionOps.queue.active_entries}</div>
                      <div className="metric-label">{locale === "zh" ? "活动队列" : "Active Queue"}</div>
                    </div>
                    <div className="metric">
                      <div className="metric-value">{executionOps.workers.active_workers}</div>
                      <div className="metric-label">{locale === "zh" ? "活动 Worker" : "Active Workers"}</div>
                    </div>
                  </div>
                  <div className="tag-row tag-row-spaced">
                    <span className="tag">
                      {locale === "zh"
                        ? `队列分布: ${formatStatusCounts(queueStatusCounts, locale)}`
                        : `Queue mix: ${formatStatusCounts(queueStatusCounts, locale)}`}
                    </span>
                    <span className="tag">
                      {locale === "zh"
                        ? `Worker 分布: ${formatStatusCounts(workerStatusCounts, locale)}`
                        : `Worker mix: ${formatStatusCounts(workerStatusCounts, locale)}`}
                    </span>
                    <span className="tag">
                      {locale === "zh"
                        ? `恢复次数: ${executionOps.summary.recovered_attempts}`
                        : `Recovered: ${executionOps.summary.recovered_attempts}`}
                    </span>
                  </div>
                  <div className="ops-form-grid">
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "目标 Attempt" : "Target Attempt"}</span>
                      <select
                        className="input"
                        value={opsAttemptId}
                        onChange={(e) => setOpsAttemptId(e.target.value)}
                        disabled={!executionOps.items.length}
                      >
                        {executionOps.items.length === 0 ? (
                          <option value="">{locale === "zh" ? "暂无 attempt" : "No attempts"}</option>
                        ) : (
                          executionOps.items.map((attempt: AttemptHistoryItem) => (
                            <option key={attempt.id} value={attempt.id}>
                              {`#${attempt.attempt_number} · ${attempt.status} · ${attempt.requested_phase ?? detail.run.current_phase}`}
                            </option>
                          ))
                        )}
                      </select>
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "目标 Phase" : "Target Phase"}</span>
                      <select
                        className="input"
                        value={opsRequestedPhase}
                        onChange={(e) => setOpsRequestedPhase(e.target.value)}
                      >
                        {PHASES.map((phase) => (
                          <option key={phase} value={phase}>
                            {phase}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "队列优先级" : "Queue Priority"}</span>
                      <input
                        className="input"
                        value={opsPriority}
                        onChange={(e) => setOpsPriority(e.target.value)}
                        placeholder="50"
                      />
                    </label>
                    <label className="ops-control-block">
                      <span>{locale === "zh" ? "原因 / 备注" : "Reason / Note"}</span>
                      <input
                        className="input"
                        value={opsReason}
                        onChange={(e) => setOpsReason(e.target.value)}
                        placeholder={locale === "zh" ? "可选，给 cancel / recover 使用" : "Optional, used by cancel / recover"}
                      />
                    </label>
                  </div>
                  <div className="ops-action-bar">
                    <button
                      className="btn btn-primary"
                      onClick={() => handleOpsAction("enqueue")}
                      disabled={opsPendingAction !== null}
                    >
                      {opsPendingAction === "enqueue"
                        ? (locale === "zh" ? "排队中…" : "Queueing…")
                        : (locale === "zh" ? "Enqueue" : "Enqueue")}
                    </button>
                    <button
                      className="btn btn-ghost"
                      onClick={() => handleOpsAction("cancel")}
                      disabled={opsPendingAction !== null || !canCancelSelected}
                    >
                      {opsPendingAction === "cancel"
                        ? (locale === "zh" ? "取消中…" : "Cancelling…")
                        : (locale === "zh" ? "Cancel" : "Cancel")}
                    </button>
                    <button
                      className="btn btn-ghost"
                      onClick={() => handleOpsAction("retry")}
                      disabled={opsPendingAction !== null || !canRetrySelected}
                    >
                      {opsPendingAction === "retry"
                        ? (locale === "zh" ? "重试中…" : "Retrying…")
                        : (locale === "zh" ? "Retry" : "Retry")}
                    </button>
                    <button
                      className="btn btn-ghost"
                      onClick={() => handleOpsAction("recover")}
                      disabled={opsPendingAction !== null || !canRecoverSelected}
                    >
                      {opsPendingAction === "recover"
                        ? (locale === "zh" ? "恢复中…" : "Recovering…")
                        : (locale === "zh" ? "Recover" : "Recover")}
                    </button>
                  </div>
                  <p className="ops-help">
                    {selectedAttempt
                      ? (locale === "zh"
                          ? `当前目标: #${selectedAttempt.attempt_number} / ${t(STATUS_LABEL[selectedAttempt.status] ?? { en: selectedAttempt.status, zh: selectedAttempt.status }, locale)}。Retry 仅允许 terminal attempt；Recover 仅允许 lease 已过期的 running/recovering attempt。`
                          : `Current target: #${selectedAttempt.attempt_number} / ${t(STATUS_LABEL[selectedAttempt.status] ?? { en: selectedAttempt.status, zh: selectedAttempt.status }, locale)}. Retry only works for terminal attempts; Recover only works for running/recovering attempts with expired leases.`)
                      : (locale === "zh"
                          ? "当前 run 还没有可操作的 attempt。可以先 enqueue 一条新 attempt。"
                          : "This run has no attempts yet. Enqueue a new attempt first.")}
                  </p>
                  {opsMessage && <p className="success-text">{opsMessage}</p>}
                  {opsError && <p className="error-text">{opsError}</p>}
                  {attemptTimeline.length > 0 ? (
                    <div className="ops-stack">
                      {[...attemptTimeline].reverse().map((entry: AttemptTimelineEntry) => (
                        <div key={entry.attempt_id} className="attempt-card">
                          <div className="attempt-card-header">
                            <div>
                              <div className="attempt-card-title">
                                {locale === "zh" ? `尝试 #${entry.attempt_number}` : `Attempt #${entry.attempt_number}`}
                              </div>
                              <div className="attempt-card-subtitle">
                                {entry.requested_phase ?? detail.run.current_phase} · {entry.trigger}
                              </div>
                            </div>
                            <div className="attempt-status-row">
                              <span className={`status-badge status-${entry.status}`}>
                                {t(STATUS_LABEL[entry.status] ?? { en: entry.status, zh: entry.status }, locale)}
                              </span>
                              {entry.queue_status && (
                                <span className={`status-badge status-${entry.queue_status}`}>
                                  {locale === "zh"
                                    ? `队列 ${t(STATUS_LABEL[entry.queue_status] ?? { en: entry.queue_status, zh: entry.queue_status }, locale)}`
                                    : `Queue ${t(STATUS_LABEL[entry.queue_status] ?? { en: entry.queue_status, zh: entry.queue_status }, locale)}`}
                                </span>
                              )}
                              {entry.worker_status && (
                                <span className={`status-badge status-${entry.worker_status}`}>
                                  {locale === "zh"
                                    ? `Worker ${t(STATUS_LABEL[entry.worker_status] ?? { en: entry.worker_status, zh: entry.worker_status }, locale)}`
                                    : `Worker ${t(STATUS_LABEL[entry.worker_status] ?? { en: entry.worker_status, zh: entry.worker_status }, locale)}`}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="attempt-meta-grid">
                            <div className="attempt-meta-block">
                              <span>{locale === "zh" ? "创建时间" : "Created"}</span>
                              <strong>{formatTimestamp(entry.created_at)}</strong>
                            </div>
                            <div className="attempt-meta-block">
                              <span>{locale === "zh" ? "开始时间" : "Started"}</span>
                              <strong>{formatTimestamp(entry.started_at)}</strong>
                            </div>
                            <div className="attempt-meta-block">
                              <span>{locale === "zh" ? "最近心跳" : "Heartbeat"}</span>
                              <strong>{formatTimestamp(entry.heartbeat_at)}</strong>
                            </div>
                            <div className="attempt-meta-block">
                              <span>{locale === "zh" ? "完成时间" : "Finished"}</span>
                              <strong>{formatTimestamp(entry.finished_at)}</strong>
                            </div>
                          </div>
                          <div className="tag-row">
                            {entry.queue_priority !== null && (
                              <span className="tag">
                                {locale === "zh" ? `优先级 ${entry.queue_priority}` : `Priority ${entry.queue_priority}`}
                              </span>
                            )}
                            {entry.worker_id && (
                              <span className="tag">
                                {locale === "zh" ? `Worker ${entry.worker_id}` : `Worker ${entry.worker_id}`}
                              </span>
                            )}
                            {entry.retry_from_attempt_number !== null && (
                              <span className="tag">
                                {locale === "zh"
                                  ? `重试自 #${entry.retry_from_attempt_number}`
                                  : `Retried from #${entry.retry_from_attempt_number}`}
                              </span>
                            )}
                            {entry.recovery_reason && (
                              <span className="tag">
                                {locale === "zh"
                                  ? `恢复原因 ${entry.recovery_reason}`
                                  : `Recovery ${entry.recovery_reason}`}
                              </span>
                            )}
                          </div>
                          {(entry.error_code || entry.error_message) && (
                            <p className="attempt-note">
                              {entry.error_code ? `${entry.error_code}: ` : ""}
                              {entry.error_message ?? ""}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="empty-state">
                      {locale === "zh" ? "当前 run 还没有 attempt 记录。" : "No attempt history yet for this run."}
                    </p>
                  )}
                </div>
              )}

              <div className="panel" style={{ marginBottom: 16 }}>
                <div className="panel-inline-header">
                  <h3>{locale === "zh" ? "Runtime Smoke" : "Runtime Smoke"}</h3>
                  <button
                    className="btn btn-primary"
                    onClick={handleRuntimeSmoke}
                    disabled={!canRunRuntimeSmoke || runningRuntimeSmoke}
                  >
                    {runningRuntimeSmoke
                      ? (locale === "zh" ? "执行中…" : "Running…")
                      : (locale === "zh" ? "执行验证" : "Run Smoke")}
                  </button>
                </div>
                {!canRunRuntimeSmoke && (
                  <p className="empty-state">
                    {locale === "zh"
                      ? "P06 脚手架尚未完成，暂不可执行 runtime smoke。"
                      : "P06 scaffold is not ready yet, so runtime smoke is unavailable."}
                  </p>
                )}
                {runtimeSmokeError && <p className="error-text">{runtimeSmokeError}</p>}
                {runtimeSmokeReport ? (
                  <div className="runtime-smoke-grid">
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "总状态" : "Overall Status"}</div>
                      <div className={`status-badge status-${runtimeSmokeReport.overall_status}`}>
                        {t(
                          STATUS_LABEL[runtimeSmokeReport.overall_status] ?? {
                            en: runtimeSmokeReport.overall_status,
                            zh: runtimeSmokeReport.overall_status,
                          },
                          locale
                        )}
                      </div>
                    </div>
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "产品名" : "Product"}</div>
                      <div className="runtime-smoke-value">
                        {runtimeSmokeReport.backend.manifest.product_name ?? "n/a"}
                      </div>
                    </div>
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "执行时间" : "Generated At"}</div>
                      <div className="runtime-smoke-value">{formatTimestamp(runtimeSmokeReport.generated_at)}</div>
                    </div>
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "写路径" : "Write Flow"}</div>
                      <div className={`status-badge status-${runtimeSmokeReport.backend.write_smoke.status}`}>
                        {t(
                          STATUS_LABEL[runtimeSmokeReport.backend.write_smoke.status] ?? {
                            en: runtimeSmokeReport.backend.write_smoke.status,
                            zh: runtimeSmokeReport.backend.write_smoke.status,
                          },
                          locale
                        )}
                      </div>
                    </div>
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "初始列表数量" : "Initial Items"}</div>
                      <div className="runtime-smoke-value">
                        {runtimeSmokeReport.backend.list_habits.item_count ?? "n/a"}
                      </div>
                    </div>
                    <div className="runtime-smoke-card">
                      <div className="runtime-smoke-label">{locale === "zh" ? "最近结果" : "Latest Outcome"}</div>
                      <div className="runtime-smoke-value">
                        {typeof runtimeSmokeState.latest_outcome === "string" ? runtimeSmokeState.latest_outcome : "n/a"}
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="empty-state">
                    {locale === "zh"
                      ? "该 run 还没有 runtime-smoke-report，可手动执行一次。"
                      : "No runtime-smoke-report yet for this run. Trigger one manually."}
                  </p>
                )}
              </div>

              {hasPhaseArtifactDashboard && (
                <div className="panel" style={{ marginBottom: 16 }}>
                  <h3 style={{ marginBottom: 16 }}>
                    {locale === "zh" ? "阶段产物概览" : "Phase Artifact Dashboard"}
                  </h3>
                  <div className="artifact-phase-stack">
                    {p02Report && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P02, locale)}</small>
                            <h4>{locale === "zh" ? "P02 证据采集摘要" : "P02 Evidence Collection"}</h4>
                          </div>
                          <span className={`status-badge status-${asBoolean(p02Report["degraded"]) ? "running" : "completed"}`}>
                            {asBoolean(p02Report["degraded"])
                              ? (locale === "zh" ? "已降级" : "Degraded")
                              : (locale === "zh" ? "稳定" : "Healthy")}
                          </span>
                        </div>
                        <div className="highlight-card">
                          <div className="artifact-summary-title">
                            {asString(p02Report["query"]) ?? detail.run.keyword}
                          </div>
                          <p className="artifact-summary-body">
                            {locale === "zh"
                              ? `请求 ${p02RequestedSources.length || p02SourceRows.length} 个来源，成功 ${p02SuccessfulSources.length} 个，失败 ${p02FailedSources.length} 个，共采集 ${asNumber(p02Report["total_records"]) ?? p02ComplaintItems.length} 条标准 complaint records。`
                              : `Requested ${p02RequestedSources.length || p02SourceRows.length} sources, succeeded on ${p02SuccessfulSources.length}, failed on ${p02FailedSources.length}, and collected ${asNumber(p02Report["total_records"]) ?? p02ComplaintItems.length} normalized complaint records.`}
                          </p>
                          <div className="tag-row">
                            <span className="tag">
                              {locale === "zh"
                                ? `成功来源: ${formatList(p02SuccessfulSources, "无")}`
                                : `Success: ${formatList(p02SuccessfulSources)}`}
                            </span>
                            {p02FailedSources.length > 0 && (
                              <span className="tag">
                                {locale === "zh"
                                  ? `失败来源: ${formatList(p02FailedSources, "无")}`
                                  : `Failed: ${formatList(p02FailedSources)}`}
                              </span>
                            )}
                          </div>
                        </div>
                        {p02SourceRows.length > 0 && (
                          <div className="source-grid" style={{ marginBottom: 14 }}>
                            {p02SourceRows.map((source) => {
                              const sourceName = asString(source["source"]) ?? "unknown";
                              const sourceStatus = asString(source["status"]) ?? "pending";
                              return (
                                <div key={sourceName} className="source-card">
                                  <div className="panel-inline-header">
                                    <strong>{sourceName}</strong>
                                    <span className={`status-badge status-${sourceStatus}`}>
                                      {t(STATUS_LABEL[sourceStatus] ?? { en: sourceStatus, zh: sourceStatus }, locale)}
                                    </span>
                                  </div>
                                  <p>
                                    {locale === "zh"
                                      ? `记录数: ${asNumber(source["record_count"]) ?? 0}`
                                      : `Records: ${asNumber(source["record_count"]) ?? 0}`}
                                  </p>
                                  {asString(source["error_message"]) && (
                                    <small>{asString(source["error_message"])}</small>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                        {p02ComplaintItems.length > 0 && (
                          <div className="quote-list">
                            {p02ComplaintItems.slice(0, 3).map((item, index) => (
                              <div key={asString(item["id"]) ?? `p02-quote-${index}`} className="quote-card">
                                <div className="panel-inline-header">
                                  <strong>{asString(item["title"]) ?? (locale === "zh" ? "无标题样本" : "Untitled sample")}</strong>
                                  <small>{asString(item["source"]) ?? "unknown"}</small>
                                </div>
                                <p>{asString(item["body"]) ?? ""}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </section>
                    )}

                    {p03PainPoints && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P03, locale)}</small>
                            <h4>{locale === "zh" ? "P03 痛点聚类" : "P03 Pain Clusters"}</h4>
                          </div>
                          <span className="status-badge status-completed">
                            {locale === "zh" ? "已聚类" : "Clustered"}
                          </span>
                        </div>
                        <div className="highlight-card">
                          <div className="artifact-summary-title">
                            {locale === "zh" ? "Top Pain Clusters" : "Top Pain Clusters"}
                          </div>
                          <p className="artifact-summary-body">
                            {locale === "zh"
                              ? `输入 ${asNumber(p03InputSummary?.["raw_records"]) ?? 0} 条原始记录，去重后 ${asNumber(p03InputSummary?.["unique_records"]) ?? 0} 条，最终形成 ${p03Clusters.length} 个痛点簇。`
                              : `Started with ${asNumber(p03InputSummary?.["raw_records"]) ?? 0} raw records, deduplicated to ${asNumber(p03InputSummary?.["unique_records"]) ?? 0}, and produced ${p03Clusters.length} stable pain clusters.`}
                          </p>
                        </div>
                        {p03Clusters.length > 0 && (
                          <div className="cluster-grid">
                            {p03Clusters.slice(0, 3).map((cluster, index) => {
                              const representativeQuotes = asStringArray(cluster["representative_quotes"]);
                              const signals = asStringArray(cluster["signals"]);
                              return (
                                <div key={asString(cluster["cluster_id"]) ?? `p03-cluster-${index}`} className="cluster-card">
                                  <div className="panel-inline-header">
                                    <strong>{asString(cluster["title"]) ?? "Untitled cluster"}</strong>
                                    <span className="tag">{asString(cluster["severity"]) ?? "n/a"}</span>
                                  </div>
                                  <p>{asString(cluster["summary"]) ?? ""}</p>
                                  <div className="tag-row">
                                    <span className="tag">
                                      {locale === "zh"
                                        ? `来源: ${asNumber(cluster["source_count"]) ?? 0}`
                                        : `Sources: ${asNumber(cluster["source_count"]) ?? 0}`}
                                    </span>
                                    <span className="tag">
                                      {locale === "zh"
                                        ? `抱怨: ${asNumber(cluster["complaint_count"]) ?? 0}`
                                        : `Complaints: ${asNumber(cluster["complaint_count"]) ?? 0}`}
                                    </span>
                                    <span className="tag">
                                      {locale === "zh"
                                        ? `证据: ${asStringArray(cluster["evidence_ids"]).length}`
                                        : `Evidence: ${asStringArray(cluster["evidence_ids"]).length}`}
                                    </span>
                                  </div>
                                  {representativeQuotes[0] && <p>{representativeQuotes[0]}</p>}
                                  {signals.length > 0 && (
                                    <div className="tag-row">
                                      {signals.slice(0, 3).map((signal) => (
                                        <span key={signal} className="tag">{signal}</span>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </section>
                    )}

                    {(p04Report || p04SelectedOpportunity) && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P04, locale)}</small>
                            <h4>{locale === "zh" ? "P04 机会评分与选择" : "P04 Opportunity Selection"}</h4>
                          </div>
                          <span className="status-badge status-completed">
                            {locale === "zh" ? "已选择" : "Selected"}
                          </span>
                        </div>
                        {p04SelectedOpportunity && (
                          <div className="highlight-card">
                            <div className="artifact-summary-title">
                              {asString(p04SelectedOpportunity["title"]) ?? "Selected opportunity"}
                            </div>
                            <p className="artifact-summary-body">
                              {asString(p04SelectedOpportunity["hypothesis"]) ?? asString(p04SelectedOpportunity["rationale"]) ?? ""}
                            </p>
                            <div className="tag-row">
                              <span className="tag">
                                {locale === "zh"
                                  ? `总分: ${asNumber(p04SelectedOpportunity["total_score"]) ?? "n/a"}`
                                  : `Score: ${asNumber(p04SelectedOpportunity["total_score"]) ?? "n/a"}`}
                              </span>
                              <span className="tag">
                                {locale === "zh"
                                  ? `证据: ${asStringArray(p04SelectedOpportunity["evidence_ids"]).length}`
                                  : `Evidence: ${asStringArray(p04SelectedOpportunity["evidence_ids"]).length}`}
                              </span>
                            </div>
                          </div>
                        )}
                        {p04Opportunities.length > 0 && (
                          <div className="opportunity-grid">
                            {p04Opportunities.slice(0, 3).map((opportunity, index) => {
                              const opportunityId = asString(opportunity["opportunity_id"]);
                              const isSelected = opportunityId !== null && opportunityId === asString(p04SelectedOpportunity?.["opportunity_id"]);
                              return (
                                <div key={opportunityId ?? `p04-opportunity-${index}`} className="opportunity-card">
                                  <div className="panel-inline-header">
                                    <strong>{asString(opportunity["title"]) ?? "Untitled opportunity"}</strong>
                                    <span className="tag">
                                      {locale === "zh"
                                        ? `分数 ${asNumber(opportunity["total_score"]) ?? "n/a"}`
                                        : `Score ${asNumber(opportunity["total_score"]) ?? "n/a"}`}
                                    </span>
                                  </div>
                                  <p>{asString(opportunity["rationale"]) ?? ""}</p>
                                  <div className="tag-row">
                                    <span className="tag">
                                      {asString(opportunity["recommendation"]) ?? "n/a"}
                                    </span>
                                    {isSelected && (
                                      <span className="tag">
                                        {locale === "zh" ? "当前选择" : "Selected"}
                                      </span>
                                    )}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </section>
                    )}

                    {(p05FeatureMap || p05Prd) && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P05, locale)}</small>
                            <h4>{locale === "zh" ? "P05 PRD 与 Feature Map" : "P05 PRD and Feature Map"}</h4>
                          </div>
                          <span className="status-badge status-completed">
                            {locale === "zh" ? "已确认" : "Confirmed"}
                          </span>
                        </div>
                        {p05PrdDocument && (
                          <div className="highlight-card">
                            <div className="artifact-summary-title">
                              {asString(p05PrdDocument["product_name"]) ?? "Generated product"}
                            </div>
                            <p className="artifact-summary-body">
                              {asString(p05PrdDocument["product_thesis"]) ?? asString(p05PrdDocument["problem_statement"]) ?? ""}
                            </p>
                            <div className="tag-row">
                              <span className="tag">
                                {locale === "zh"
                                  ? `P0: ${asStringArray(p05PrdDocument["p0_feature_ids"]).length}`
                                  : `P0: ${asStringArray(p05PrdDocument["p0_feature_ids"]).length}`}
                              </span>
                              <span className="tag">
                                {locale === "zh"
                                  ? `P1: ${asStringArray(p05PrdDocument["p1_feature_ids"]).length}`
                                  : `P1: ${asStringArray(p05PrdDocument["p1_feature_ids"]).length}`}
                              </span>
                              <span className="tag">
                                {locale === "zh"
                                  ? `Blocked: ${asStringArray(p05PrdDocument["blocked_feature_ids"]).length}`
                                  : `Blocked: ${asStringArray(p05PrdDocument["blocked_feature_ids"]).length}`}
                              </span>
                            </div>
                          </div>
                        )}
                        {p05Features.length > 0 && (
                          <div className="feature-grid">
                            {p05Features.map((feature, index) => {
                              const featureStatus = asString(feature["status"]) ?? "included";
                              return (
                                <div
                                  key={asString(feature["feature_id"]) ?? `p05-feature-${index}`}
                                  className={`feature-card${featureStatus === "blocked" ? " feature-card-blocked" : ""}`}
                                >
                                  <div className="panel-inline-header">
                                    <strong>{asString(feature["name"]) ?? "Untitled feature"}</strong>
                                    <span className="tag">{asString(feature["priority"]) ?? "n/a"}</span>
                                  </div>
                                  <p>{asString(feature["rationale"]) ?? ""}</p>
                                  <div className="tag-row">
                                    <span className="tag">
                                      {asString(feature["capability"]) ?? "n/a"}
                                    </span>
                                    <span className="tag">
                                      {locale === "zh"
                                        ? `证据 ${asStringArray(feature["evidence_ids"]).length}`
                                        : `Evidence ${asStringArray(feature["evidence_ids"]).length}`}
                                    </span>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                        {p05CompatibilitySummary && (
                          <div className="tag-row artifact-footnotes">
                            <span className="tag">
                              {locale === "zh"
                                ? `支持 ${asNumber(p05CompatibilitySummary["supported_count"]) ?? 0}`
                                : `Supported ${asNumber(p05CompatibilitySummary["supported_count"]) ?? 0}`}
                            </span>
                            <span className="tag">
                              {locale === "zh"
                                ? `阻塞 ${asNumber(p05CompatibilitySummary["blocked_count"]) ?? 0}`
                                : `Blocked ${asNumber(p05CompatibilitySummary["blocked_count"]) ?? 0}`}
                            </span>
                          </div>
                        )}
                      </section>
                    )}

                    {p06Validation && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P06, locale)}</small>
                            <h4>{locale === "zh" ? "P06 脚手架验证" : "P06 Scaffold Validation"}</h4>
                          </div>
                          <span className="status-badge status-completed">
                            {locale === "zh" ? "已验证" : "Validated"}
                          </span>
                        </div>
                        <div className="highlight-card">
                          <div className="artifact-summary-title">
                            {locale === "zh" ? "输出目录" : "Output Root"}
                          </div>
                          <p className="artifact-summary-body">
                            {asString(p06Validation["output_root"]) ?? "n/a"}
                          </p>
                        </div>
                        {p06Checks.length > 0 && (
                          <div className="feature-grid">
                            {p06Checks.map((check, index) => {
                              const checkStatus = asString(check["status"]) ?? "pending";
                              return (
                                <div key={asString(check["name"]) ?? `p06-check-${index}`} className="check-card">
                                  <div className="panel-inline-header">
                                    <strong>
                                      {readLocalizedField(check, "name", locale) ?? asString(check["name"]) ?? "Unnamed check"}
                                    </strong>
                                    <span className={`status-badge status-${checkStatus}`}>
                                      {t(STATUS_LABEL[checkStatus] ?? { en: checkStatus, zh: checkStatus }, locale)}
                                    </span>
                                  </div>
                                  <p>{readLocalizedField(check, "detail", locale) ?? ""}</p>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </section>
                    )}

                    {runtimeSmokeReport && (
                      <section className="artifact-phase-block">
                        <div className="phase-card-header">
                          <div>
                            <small>{t(PHASE_LABEL.P07, locale)}</small>
                            <h4>{locale === "zh" ? "P07 Runtime Smoke 结果" : "P07 Runtime Smoke Result"}</h4>
                          </div>
                          <span className={`status-badge status-${runtimeSmokeReport.overall_status}`}>
                            {t(
                              STATUS_LABEL[runtimeSmokeReport.overall_status] ?? {
                                en: runtimeSmokeReport.overall_status,
                                zh: runtimeSmokeReport.overall_status,
                              },
                              locale
                            )}
                          </span>
                        </div>
                        <div className="highlight-card">
                          <div className="artifact-summary-title">
                            {runtimeSmokeReport.backend.manifest.product_name ?? detail.run.keyword}
                          </div>
                          <p className="artifact-summary-body">
                            {locale === "zh"
                              ? `最近一次脚本化运行验证执行于 ${formatTimestamp(runtimeSmokeReport.generated_at)}。`
                              : `Latest scripted runtime smoke executed at ${formatTimestamp(runtimeSmokeReport.generated_at)}.`}
                          </p>
                          <div className="tag-row">
                            <span className="tag">install: {runtimeSmokeReport.frontend.install.status}</span>
                            <span className="tag">build: {runtimeSmokeReport.frontend.build.status}</span>
                            <span className="tag">write: {runtimeSmokeReport.backend.write_smoke.status}</span>
                          </div>
                        </div>
                        {runtimeSmokeReport.notes.length > 0 && (
                          <div className="bullet-stack">
                            {runtimeSmokeReport.notes.map((note) => (
                              <p key={note}>{note}</p>
                            ))}
                          </div>
                        )}
                      </section>
                    )}
                  </div>
                </div>
              )}

              {/* Artifacts */}
              {artifacts.length > 0 && (
                <div className="panel">
                  <h3 style={{ marginBottom: 16 }}>
                    {locale === "zh" ? "产物列表" : "Artifacts"}
                  </h3>
                  <div className="artifact-list">
                    {detail.artifacts.map((a: ArtifactRecord) => (
                      <div key={a.id} className="artifact-item">
                        <div className="artifact-name">{a.artifact_name}</div>
                        <div className="artifact-meta">
                          <span className="artifact-phase">{a.phase_name}</span>
                          <span className="artifact-format">{a.format}</span>
                        </div>
                        <div className="artifact-date">{formatTimestamp(a.created_at)}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
