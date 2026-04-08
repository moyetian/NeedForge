from __future__ import annotations

from collections.abc import Iterable
from typing import Any

AUTOMATION_MODES = ("manual", "semi-auto", "auto")
APPROVAL_PHASES = ("P02", "P03", "P04", "P05", "P06", "P07")
GUARDRAIL_DEGRADE_STRATEGIES = ("strict", "phase-safe", "best-effort")
GUARDRAIL_FIELD_NAMES = (
    "llm_token_budget",
    "usd_budget",
    "timeout_seconds",
    "max_retry_attempts",
    "degrade_strategy",
)
DEFAULT_REQUIRED_APPROVAL_PHASES: dict[str, list[str]] = {
    "manual": list(APPROVAL_PHASES),
    "semi-auto": ["P04", "P05"],
    "auto": [],
}
DEFAULT_GUARDRAILS_BY_MODE: dict[str, dict[str, Any]] = {
    "manual": {
        "llm_token_budget": 250000,
        "usd_budget": 25.0,
        "timeout_seconds": 7200,
        "max_retry_attempts": 0,
        "degrade_strategy": "strict",
    },
    "semi-auto": {
        "llm_token_budget": 180000,
        "usd_budget": 15.0,
        "timeout_seconds": 3600,
        "max_retry_attempts": 1,
        "degrade_strategy": "phase-safe",
    },
    "auto": {
        "llm_token_budget": 120000,
        "usd_budget": 10.0,
        "timeout_seconds": 2400,
        "max_retry_attempts": 2,
        "degrade_strategy": "best-effort",
    },
}


def validate_execution_mode(value: str | None) -> str:
    mode = (value or "manual").strip()
    if mode not in AUTOMATION_MODES:
        raise ValueError(f"unsupported execution mode: {value}")
    return mode


def validate_required_approval_phases(values: Iterable[Any] | None) -> list[str] | None:
    if values is None:
        return None
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("required approval phases must be strings")
        phase = value.strip().upper()
        if phase not in APPROVAL_PHASES:
            raise ValueError(f"unsupported approval phase: {value}")
        if phase not in seen:
            normalized.append(phase)
            seen.add(phase)
    return normalized


def validate_guardrails(values: dict[str, Any] | None) -> dict[str, Any] | None:
    if values is None:
        return None
    if not isinstance(values, dict):
        raise ValueError("guardrails must be an object")

    normalized: dict[str, Any] = {}
    if "llm_token_budget" in values:
        raw = values["llm_token_budget"]
        if not isinstance(raw, int) or raw <= 0:
            raise ValueError("llm_token_budget must be a positive integer")
        normalized["llm_token_budget"] = raw

    if "usd_budget" in values:
        raw = values["usd_budget"]
        if not isinstance(raw, (int, float)) or float(raw) <= 0:
            raise ValueError("usd_budget must be a positive number")
        normalized["usd_budget"] = round(float(raw), 2)

    if "timeout_seconds" in values:
        raw = values["timeout_seconds"]
        if not isinstance(raw, int) or raw <= 0:
            raise ValueError("timeout_seconds must be a positive integer")
        normalized["timeout_seconds"] = raw

    if "max_retry_attempts" in values:
        raw = values["max_retry_attempts"]
        if not isinstance(raw, int) or raw < 0:
            raise ValueError("max_retry_attempts must be a non-negative integer")
        normalized["max_retry_attempts"] = raw

    if "degrade_strategy" in values:
        raw = values["degrade_strategy"]
        if not isinstance(raw, str) or raw.strip() not in GUARDRAIL_DEGRADE_STRATEGIES:
            raise ValueError(f"unsupported degrade strategy: {raw}")
        normalized["degrade_strategy"] = raw.strip()

    return normalized


def _extract_guardrail_payload(automation_settings: dict[str, Any]) -> dict[str, Any]:
    guardrails = automation_settings.get("guardrails")
    return guardrails if isinstance(guardrails, dict) else {}


def build_automation_constraints(
    existing_constraints: dict[str, Any] | None,
    *,
    execution_mode: str,
    required_approval_phases: list[str] | None = None,
    guardrails: dict[str, Any] | None = None,
    updated_by: str = "api",
    updated_at: str | None = None,
) -> dict[str, Any]:
    constraints = dict(existing_constraints or {})
    existing_automation = constraints.get("automation")
    automation = dict(existing_automation) if isinstance(existing_automation, dict) else {}

    mode = validate_execution_mode(execution_mode)
    normalized_required = validate_required_approval_phases(required_approval_phases)
    if normalized_required is None:
        normalized_required = list(DEFAULT_REQUIRED_APPROVAL_PHASES[mode])
    normalized_guardrails = validate_guardrails(guardrails)
    existing_guardrails = _extract_guardrail_payload(automation)
    configured_existing_guardrails = {
        key: existing_guardrails[key]
        for key in GUARDRAIL_FIELD_NAMES
        if key in existing_guardrails
    }
    effective_guardrails = dict(DEFAULT_GUARDRAILS_BY_MODE[mode])
    effective_guardrails.update(configured_existing_guardrails)
    if normalized_guardrails is not None:
        effective_guardrails.update(normalized_guardrails)

    automation.update(
        {
            "mode": mode,
            "required_approval_phases": normalized_required,
            "updated_by": updated_by,
            "guardrails": {
                **effective_guardrails,
                "updated_by": updated_by,
                **({"updated_at": updated_at} if updated_at is not None else {}),
            },
        }
    )
    if updated_at is not None:
        automation["updated_at"] = updated_at
    constraints["automation"] = automation
    return constraints


def resolve_automation_settings(
    constraints: dict[str, Any] | None,
    *,
    current_phase: str | None = None,
) -> dict[str, Any]:
    source = constraints or {}
    automation = source.get("automation")
    automation_settings = automation if isinstance(automation, dict) else {}

    execution_mode = validate_execution_mode(
        str(automation_settings.get("mode") or source.get("execution_mode") or "manual")
    )
    configured_required = validate_required_approval_phases(automation_settings.get("required_approval_phases"))
    required_approval_phases = (
        configured_required
        if configured_required is not None
        else list(DEFAULT_REQUIRED_APPROVAL_PHASES[execution_mode])
    )
    guardrail_settings = _extract_guardrail_payload(automation_settings)
    configured_guardrails = validate_guardrails(guardrail_settings)
    resolved_guardrails = dict(DEFAULT_GUARDRAILS_BY_MODE[execution_mode])
    if configured_guardrails is not None:
        resolved_guardrails.update(configured_guardrails)
    auto_approve_phases = [phase for phase in APPROVAL_PHASES if phase not in required_approval_phases]
    phase_policy = [
        {
            "phase": phase,
            "requires_approval": phase in required_approval_phases,
            "execution_action": "approval_required" if phase in required_approval_phases else "auto_advance",
        }
        for phase in APPROVAL_PHASES
    ]
    current_phase_requires_approval = current_phase in required_approval_phases if current_phase else False

    return {
        "mode": execution_mode,
        "available_modes": list(AUTOMATION_MODES),
        "approval_policy": {
            "available_phases": list(APPROVAL_PHASES),
            "required_phases": required_approval_phases,
            "auto_approve_phases": auto_approve_phases,
            "phase_policy": phase_policy,
            "is_custom": configured_required is not None,
            "updated_at": automation_settings.get("updated_at"),
            "updated_by": automation_settings.get("updated_by") or "",
        },
        "guardrails": {
            **resolved_guardrails,
            "available_degrade_strategies": list(GUARDRAIL_DEGRADE_STRATEGIES),
            "default_values": dict(DEFAULT_GUARDRAILS_BY_MODE[execution_mode]),
            "is_custom": bool(configured_guardrails),
            "updated_at": guardrail_settings.get("updated_at"),
            "updated_by": guardrail_settings.get("updated_by") or "",
        },
        "current_phase_requires_approval": current_phase_requires_approval,
        "current_phase_action": "approval_required" if current_phase_requires_approval else "auto_advance",
    }
