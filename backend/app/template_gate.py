from __future__ import annotations

from typing import Any

from .template_scaffold import get_template_scaffold_contract
from .template_smoke_gate import get_template_smoke_gate_plan
from .template_registry import extract_template_id, get_template_definition


def resolve_run_template_definition(run: Any):
    constraints = getattr(run, "constraints", {})
    if isinstance(run, dict):
        constraints = run.get("constraints", {})
    template_id = extract_template_id(constraints)
    template = get_template_definition(template_id)
    if template is None:
        raise ValueError(f"template `{template_id}` is not registered")
    return template


def ensure_template_generation_enabled(run: Any, *, phase_name: str) -> Any:
    template = resolve_run_template_definition(run)
    scaffold_contract = get_template_scaffold_contract(template.template_id)
    if scaffold_contract is None or scaffold_contract.status != "available":
        raise ValueError(
            f"{phase_name} is unavailable for template `{template.template_id}` "
            f"because scaffold_contract status is `{scaffold_contract.status if scaffold_contract is not None else 'missing'}`."
        )
    return template


def template_generation_gate_reason(run: Any, *, phase_name: str) -> str | None:
    try:
        template = resolve_run_template_definition(run)
    except ValueError as exc:
        return str(exc)
    scaffold_contract = get_template_scaffold_contract(template.template_id)
    if scaffold_contract is None or scaffold_contract.status != "available":
        return (
            f"{phase_name} is unavailable for template `{template.template_id}` "
            f"because scaffold_contract status is `{scaffold_contract.status if scaffold_contract is not None else 'missing'}`."
        )
    return None


def ensure_runtime_smoke_enabled(run: Any, *, phase_name: str) -> Any:
    template = resolve_run_template_definition(run)
    smoke_gate = get_template_smoke_gate_plan(template.template_id)
    if smoke_gate is None or smoke_gate.status != "available" or any(stage.status != "available" for stage in smoke_gate.stages):
        raise ValueError(
            f"{phase_name} is unavailable for template `{template.template_id}` "
            f"because smoke_gate status is `{smoke_gate.status if smoke_gate is not None else 'missing'}`."
        )
    return template
