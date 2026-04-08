from __future__ import annotations

from typing import Any

PHASE_ORDER = {"P01": 1, "P02": 2, "P03": 3, "P04": 4, "P05": 5, "P06": 6, "P07": 7}
TEMPLATE_RECONCILIATION_REQUIRED_PHASE = "P05"
TEMPLATE_RECONCILIATION_BASE_PHASE = "P04"


def phase_order(phase_name: str | None) -> int:
    if not isinstance(phase_name, str):
        return 0
    return PHASE_ORDER.get(phase_name.strip(), 0)


def phase_at_or_after(phase_name: str | None, threshold: str) -> bool:
    return phase_order(phase_name) >= phase_order(threshold)


def get_template_reconciliation(constraints: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(constraints, dict):
        return None
    payload = constraints.get("template_reconciliation")
    return payload if isinstance(payload, dict) else None


def pending_template_reconciliation(constraints: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = get_template_reconciliation(constraints)
    if payload is None:
        return None
    if str(payload.get("status", "pending")) != "pending":
        return None
    return payload


def required_template_reconciliation_phase(constraints: dict[str, Any] | None) -> str | None:
    payload = pending_template_reconciliation(constraints)
    if payload is None:
        return None
    required_phase = str(payload.get("required_phase", TEMPLATE_RECONCILIATION_REQUIRED_PHASE)).strip()
    return required_phase if required_phase in PHASE_ORDER else TEMPLATE_RECONCILIATION_REQUIRED_PHASE


def normalize_requested_phase_for_template(
    constraints: dict[str, Any] | None,
    requested_phase: str | None,
    *,
    fallback_phase: str,
) -> tuple[str, dict[str, Any] | None]:
    normalized_phase = requested_phase or fallback_phase
    reconciliation = pending_template_reconciliation(constraints)
    required_phase = required_template_reconciliation_phase(constraints)
    if reconciliation is None or required_phase is None:
        return normalized_phase, None
    if phase_order(normalized_phase) <= phase_order(required_phase):
        return normalized_phase, None
    return required_phase, {
        "required_phase": required_phase,
        "requested_phase": normalized_phase,
        "reason": str(reconciliation.get("reason", "template_selection_changed")),
        "updated_at": str(reconciliation.get("updated_at", "")),
        "template_id": str(reconciliation.get("template_id", "")),
        "previous_template_id": str(reconciliation.get("previous_template_id", "")),
    }


def artifact_is_stale_for_template(artifact: Any, constraints: dict[str, Any] | None) -> bool:
    reconciliation = get_template_reconciliation(constraints)
    if reconciliation is None:
        return False
    updated_at = str(reconciliation.get("updated_at", "")).strip()
    if not updated_at:
        return False
    phase_name = getattr(artifact, "phase_name", "")
    created_at = getattr(artifact, "created_at", "")
    return phase_at_or_after(phase_name, TEMPLATE_RECONCILIATION_REQUIRED_PHASE) and str(created_at) < updated_at


def decision_is_stale_for_template(decision: Any, constraints: dict[str, Any] | None) -> bool:
    reconciliation = get_template_reconciliation(constraints)
    if reconciliation is None:
        return False
    updated_at = str(reconciliation.get("updated_at", "")).strip()
    if not updated_at:
        return False
    phase_name = getattr(decision, "phase_name", "")
    created_at = getattr(decision, "created_at", "")
    return phase_at_or_after(phase_name, TEMPLATE_RECONCILIATION_REQUIRED_PHASE) and str(created_at) < updated_at
