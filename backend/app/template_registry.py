from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .localization import LocalizedText, localized_text, localized_text_list

TEMPLATE_REGISTRY_SCHEMA_NAME = "template-registry"
TEMPLATE_REGISTRY_SCHEMA_VERSION = "1.0.0"
TEMPLATE_CAPABILITY_SCHEMA_NAME = "template-capability"
TEMPLATE_CAPABILITY_SCHEMA_VERSION = "1.0.0"
DEFAULT_TEMPLATE_ID = "react-fastapi-sqlite"


@dataclass(slots=True)
class TemplateCapabilityDefinition:
    capability: str
    display_name: str
    display_name_localized: LocalizedText
    support_level: str
    notes: str | None = None
    notes_localized: LocalizedText | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TemplateDefinition:
    template_id: str
    name: str
    name_localized: LocalizedText
    description: str
    description_localized: LocalizedText
    lifecycle: str
    generation_status: str
    default_selected: bool
    frontend_stack: str
    backend_stack: str
    datastore: str
    capability_schema_name: str = TEMPLATE_CAPABILITY_SCHEMA_NAME
    capability_schema_version: str = TEMPLATE_CAPABILITY_SCHEMA_VERSION
    capabilities: tuple[TemplateCapabilityDefinition, ...] = ()
    template_guardrails: tuple[str, ...] = ()
    template_guardrails_localized: tuple[LocalizedText, ...] = ()

    def capability_summary(self) -> dict[str, int]:
        summary = {"supported": 0, "planned": 0, "unsupported": 0}
        for capability in self.capabilities:
            summary[capability.support_level] = summary.get(capability.support_level, 0) + 1
        return summary

    def capability_map(self) -> dict[str, TemplateCapabilityDefinition]:
        return {capability.capability: capability for capability in self.capabilities}

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["capability_summary"] = self.capability_summary()
        return payload


@dataclass(slots=True)
class TemplateCapabilityResolution:
    template_id: str
    capability: str
    supported: bool
    reason: str | None = None
    reason_localized: LocalizedText | None = None
    contract: TemplateCapabilityDefinition | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_TEMPLATE_REGISTRY: dict[str, TemplateDefinition] = {
    DEFAULT_TEMPLATE_ID: TemplateDefinition(
        template_id=DEFAULT_TEMPLATE_ID,
        name="React + FastAPI + SQLite",
        name_localized=localized_text("React + FastAPI + SQLite", "React + FastAPI + SQLite"),
        description="Current GA template for deterministic single-user CRUD and utility web apps.",
        description_localized=localized_text(
            "Current GA template for deterministic single-user CRUD and utility web apps.",
            "当前正式可用的模板，面向确定性的单用户 CRUD 与工具型 Web 应用。",
        ),
        lifecycle="active",
        generation_status="available",
        default_selected=True,
        frontend_stack="React 18 + Vite + TypeScript",
        backend_stack="FastAPI + Python 3.12",
        datastore="SQLite",
        capabilities=(
            TemplateCapabilityDefinition(
                capability="basic_stats",
                display_name="Basic Stats",
                display_name_localized=localized_text("Basic Stats", "基础统计"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="crud",
                display_name="CRUD",
                display_name_localized=localized_text("CRUD", "增删改查"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="filters",
                display_name="Filters",
                display_name_localized=localized_text("Filters", "筛选"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="forms",
                display_name="Forms",
                display_name_localized=localized_text("Forms", "表单"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="lists",
                display_name="Lists",
                display_name_localized=localized_text("Lists", "列表"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="notes",
                display_name="Notes",
                display_name_localized=localized_text("Notes", "笔记"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="reminders",
                display_name="Reminders",
                display_name_localized=localized_text("Reminders", "提醒"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="tags",
                display_name="Tags",
                display_name_localized=localized_text("Tags", "标签"),
                support_level="supported",
            ),
        ),
        template_guardrails=(
            "Every feature must retain evidence traceability through P05 and P06.",
            "Realtime collaboration, native mobile shells, and always-on AI surfaces remain out of scope.",
            "Runtime smoke must stay green before this template can pass a release gate.",
        ),
        template_guardrails_localized=tuple(
            localized_text_list(
                (
                    "Every feature must retain evidence traceability through P05 and P06.",
                    "Realtime collaboration, native mobile shells, and always-on AI surfaces remain out of scope.",
                    "Runtime smoke must stay green before this template can pass a release gate.",
                ),
                (
                    "每个功能在 P05 与 P06 都必须保留证据追溯链。",
                    "实时协作、原生移动端外壳和常驻 AI 界面仍然超出当前模板范围。",
                    "只有 runtime smoke 持续为绿，这个模板才可通过 release gate。",
                ),
            )
        ),
    ),
    "nextjs-supabase": TemplateDefinition(
        template_id="nextjs-supabase",
        name="Next.js + Supabase",
        name_localized=localized_text("Next.js + Supabase", "Next.js + Supabase"),
        description="Preview second template for productized web apps with hosted auth/data primitives.",
        description_localized=localized_text(
            "Preview second template for productized web apps with hosted auth/data primitives.",
            "预览中的第二模板，面向带托管认证和数据基础设施的产品化 Web 应用。",
        ),
        lifecycle="planned",
        generation_status="available",
        default_selected=False,
        frontend_stack="Next.js App Router + TypeScript",
        backend_stack="Supabase Edge / Hosted Services",
        datastore="Postgres (Supabase)",
        capabilities=(
            TemplateCapabilityDefinition(
                capability="basic_stats",
                display_name="Basic Stats",
                display_name_localized=localized_text("Basic Stats", "基础统计"),
                support_level="supported",
                notes="Capability shape is drafted and now covered by preview smoke gates, while hosted persistence remains outside the current release gate baseline.",
                notes_localized=localized_text(
                    "Capability shape is drafted and now covered by preview smoke gates, while hosted persistence remains outside the current release gate baseline.",
                    "能力边界已初步定义，且已纳入预览 smoke gate；但托管持久化仍不在当前 release gate baseline 内。",
                ),
            ),
            TemplateCapabilityDefinition(
                capability="crud",
                display_name="CRUD",
                display_name_localized=localized_text("CRUD", "增删改查"),
                support_level="supported",
                notes="CRUD is available in the preview scaffold through local-state interactions while Supabase persistence remains planned.",
                notes_localized=localized_text(
                    "CRUD is available in the preview scaffold through local-state interactions while Supabase persistence remains planned.",
                    "当前预览脚手架已通过本地状态交互提供 CRUD，真正的 Supabase 持久化仍待后续落地。",
                ),
            ),
            TemplateCapabilityDefinition(
                capability="filters",
                display_name="Filters",
                display_name_localized=localized_text("Filters", "筛选"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="forms",
                display_name="Forms",
                display_name_localized=localized_text("Forms", "表单"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="lists",
                display_name="Lists",
                display_name_localized=localized_text("Lists", "列表"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="notes",
                display_name="Notes",
                display_name_localized=localized_text("Notes", "笔记"),
                support_level="planned",
            ),
            TemplateCapabilityDefinition(
                capability="tags",
                display_name="Tags",
                display_name_localized=localized_text("Tags", "标签"),
                support_level="supported",
            ),
            TemplateCapabilityDefinition(
                capability="reminders",
                display_name="Reminders",
                display_name_localized=localized_text("Reminders", "提醒"),
                support_level="unsupported",
                notes="Reminder delivery and scheduling contracts are not defined for this template yet.",
                notes_localized=localized_text(
                    "Reminder delivery and scheduling contracts are not defined for this template yet.",
                    "这个模板的提醒投递与调度契约尚未定义。",
                ),
            ),
        ),
        template_guardrails=(
            "Preview scaffold generation and template-specific smoke gates are enabled, but hosted auth/data delivery still remains outside the preview release baseline.",
            "Only registry-declared capabilities may be considered when comparing future feature compatibility.",
            "This template may pass preview release gates, but promotion beyond preview still requires Supabase-backed persistence and auth contracts.",
        ),
        template_guardrails_localized=tuple(
            localized_text_list(
                (
                    "Preview scaffold generation and template-specific smoke gates are enabled, but hosted auth/data delivery still remains outside the preview release baseline.",
                    "Only registry-declared capabilities may be considered when comparing future feature compatibility.",
                    "This template may pass preview release gates, but promotion beyond preview still requires Supabase-backed persistence and auth contracts.",
                ),
                (
                    "当前已开放预览脚手架生成和模板级 smoke gate，但托管认证/数据交付仍不在预览版 release baseline 内。",
                    "比较后续 feature compatibility 时，只能使用注册表中声明的能力。",
                    "这个模板可以通过预览版 release gate，但若要进一步提升状态，仍需补齐基于 Supabase 的持久化与认证契约。",
                ),
            )
        ),
    ),
}


def normalize_template_id(template_id: str | None) -> str:
    if isinstance(template_id, str) and template_id.strip():
        return template_id.strip()
    return DEFAULT_TEMPLATE_ID


def extract_template_id(constraints: dict[str, Any] | None) -> str:
    if not isinstance(constraints, dict):
        return DEFAULT_TEMPLATE_ID
    template_id = constraints.get("template_id")
    if isinstance(template_id, str) and template_id.strip():
        return template_id.strip()
    legacy_template = constraints.get("template")
    if isinstance(legacy_template, str) and legacy_template.strip():
        return legacy_template.strip()
    return DEFAULT_TEMPLATE_ID


def list_template_definitions() -> list[TemplateDefinition]:
    return list(_TEMPLATE_REGISTRY.values())


def get_template_definition(template_id: str | None) -> TemplateDefinition | None:
    normalized = normalize_template_id(template_id)
    return _TEMPLATE_REGISTRY.get(normalized)


def is_registered_template_id(template_id: str | None) -> bool:
    return get_template_definition(template_id) is not None


def resolve_template_capability(template_id: str | None, capability: str) -> TemplateCapabilityResolution:
    entry = get_template_definition(template_id)
    normalized_template_id = normalize_template_id(template_id)
    if entry is None:
        return TemplateCapabilityResolution(
            template_id=normalized_template_id,
            capability=capability,
            supported=False,
            reason=f"Template `{normalized_template_id}` is not registered.",
            reason_localized=localized_text(
                f"Template `{normalized_template_id}` is not registered.",
                f"模板 `{normalized_template_id}` 尚未注册。",
            ),
        )

    contract = entry.capability_map().get(capability)
    if entry.generation_status != "available":
        return TemplateCapabilityResolution(
            template_id=entry.template_id,
            capability=capability,
            supported=False,
            reason=f"Template `{entry.template_id}` is registered but not yet enabled for scaffold generation.",
            reason_localized=localized_text(
                f"Template `{entry.template_id}` is registered but not yet enabled for scaffold generation.",
                f"模板 `{entry.template_id}` 已注册，但尚未启用脚手架生成。",
            ),
            contract=contract,
        )
    if contract is None:
        return TemplateCapabilityResolution(
            template_id=entry.template_id,
            capability=capability,
            supported=False,
            reason=f"Capability `{capability}` is not declared in template `{entry.template_id}`.",
            reason_localized=localized_text(
                f"Capability `{capability}` is not declared in template `{entry.template_id}`.",
                f"模板 `{entry.template_id}` 未声明能力 `{capability}`。",
            ),
        )
    if contract.support_level != "supported":
        return TemplateCapabilityResolution(
            template_id=entry.template_id,
            capability=capability,
            supported=False,
            reason=contract.notes
            or f"Capability `{capability}` is declared as `{contract.support_level}` for template `{entry.template_id}`.",
            reason_localized=contract.notes_localized
            or localized_text(
                f"Capability `{capability}` is declared as `{contract.support_level}` for template `{entry.template_id}`.",
                f"模板 `{entry.template_id}` 将能力 `{capability}` 标记为 `{contract.support_level}`。",
            ),
            contract=contract,
        )
    return TemplateCapabilityResolution(
        template_id=entry.template_id,
        capability=capability,
        supported=True,
        contract=contract,
    )
