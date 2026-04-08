from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .localization import LocalizedText, localized_text

TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_NAME = "template-scaffold-contract"
TEMPLATE_SCAFFOLD_CONTRACT_SCHEMA_VERSION = "1.0.0"


@dataclass(slots=True)
class TemplateScaffoldCommand:
    command_id: str
    stage: str
    command: str
    required: bool
    description: str
    description_localized: LocalizedText

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TemplateScaffoldContract:
    template_id: str
    contract_id: str
    status: str
    output_root: str
    app_manifest_path: str
    frontend_root: str
    backend_root: str | None
    data_root: str | None
    required_paths: tuple[str, ...]
    manifest_fields: tuple[str, ...]
    validation_checks: tuple[str, ...]
    commands: tuple[TemplateScaffoldCommand, ...]
    notes: tuple[str, ...]
    notes_localized: tuple[LocalizedText, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_SCAFFOLD_CONTRACTS: dict[str, TemplateScaffoldContract] = {
    "react-fastapi-sqlite": TemplateScaffoldContract(
        template_id="react-fastapi-sqlite",
        contract_id="react-fastapi-sqlite@1.0.0",
        status="available",
        output_root="output/app",
        app_manifest_path="output/app/app-manifest.json",
        frontend_root="output/app/frontend",
        backend_root="output/app/backend",
        data_root="output/app/data",
        required_paths=(
            "app-manifest.json",
            "README.md",
            "backend/app/__init__.py",
            "backend/app/main.py",
            "backend/pyproject.toml",
            "frontend/package.json",
            "frontend/src/App.tsx",
            "frontend/src/main.tsx",
        ),
        manifest_fields=(
            "template_id",
            "scaffold_contract_id",
            "run_id",
            "selected_opportunity_id",
            "product_name",
            "product_name_localized",
            "product_thesis",
            "product_thesis_localized",
            "included_feature_ids",
            "blocked_feature_ids",
            "excluded_feature_ids",
            "evidence_ids",
            "guardrails",
            "guardrails_localized",
        ),
        validation_checks=(
            "required-files-present",
            "backend-python-compile",
            "feature-manifest-sync",
            "manual-runtime-smoke",
        ),
        commands=(
            TemplateScaffoldCommand(
                command_id="frontend-install",
                stage="build",
                command="npm install --prefix output/app/frontend",
                required=True,
                description="Install frontend dependencies for the generated Vite app.",
                description_localized=localized_text(
                    "Install frontend dependencies for the generated Vite app.",
                    "为生成的 Vite 前端安装依赖。",
                ),
            ),
            TemplateScaffoldCommand(
                command_id="frontend-build",
                stage="build",
                command="npm run build --prefix output/app/frontend",
                required=True,
                description="Build the generated frontend bundle.",
                description_localized=localized_text(
                    "Build the generated frontend bundle.",
                    "构建生成后的前端产物。",
                ),
            ),
            TemplateScaffoldCommand(
                command_id="backend-run",
                stage="runtime",
                command="PYTHONPATH=output/app/backend uvicorn app.main:app --app-dir output/app/backend",
                required=True,
                description="Run the generated FastAPI backend for smoke verification.",
                description_localized=localized_text(
                    "Run the generated FastAPI backend for smoke verification.",
                    "运行生成后的 FastAPI 后端以完成 smoke 验证。",
                ),
            ),
        ),
        notes=(
            "This is the current production template used by P06 and P07.",
            "The SQLite file is created at runtime and is therefore not part of the static required file set.",
        ),
        notes_localized=(
            localized_text(
                "This is the current production template used by P06 and P07.",
                "这是当前被 P06 和 P07 使用的正式模板。",
            ),
            localized_text(
                "The SQLite file is created at runtime and is therefore not part of the static required file set.",
                "SQLite 文件会在运行时创建，因此不属于静态必需文件集合。",
            ),
        ),
    ),
    "nextjs-supabase": TemplateScaffoldContract(
        template_id="nextjs-supabase",
        contract_id="nextjs-supabase@0.1.0-preview",
        status="available",
        output_root="output/app",
        app_manifest_path="output/app/app-manifest.json",
        frontend_root="output/app/frontend",
        backend_root=None,
        data_root="output/app/supabase",
        required_paths=(
            "app-manifest.json",
            "README.md",
            "frontend/package.json",
            "frontend/next-env.d.ts",
            "frontend/next.config.mjs",
            "frontend/app/globals.css",
            "frontend/app/layout.tsx",
            "frontend/app/page.tsx",
            "frontend/components/tracker-shell.tsx",
            "frontend/lib/supabase/client.ts",
            "frontend/lib/supabase/server.ts",
            "frontend/.env.example",
            "supabase/config.toml",
            "supabase/migrations/0001_initial.sql",
        ),
        manifest_fields=(
            "template_id",
            "scaffold_contract_id",
            "run_id",
            "selected_opportunity_id",
            "product_name",
            "product_name_localized",
            "product_thesis",
            "product_thesis_localized",
            "included_feature_ids",
            "blocked_feature_ids",
            "excluded_feature_ids",
            "evidence_ids",
            "required_env_vars",
            "supabase_features",
            "guardrails",
            "guardrails_localized",
        ),
        validation_checks=(
            "required-files-present",
            "frontend-build",
            "supabase-config-present",
            "feature-manifest-sync",
            "release-gate-ready",
        ),
        commands=(
            TemplateScaffoldCommand(
                command_id="frontend-install",
                stage="build",
                command="npm install --prefix output/app/frontend",
                required=True,
                description="Install frontend dependencies for the generated Next.js app.",
                description_localized=localized_text(
                    "Install frontend dependencies for the generated Next.js app.",
                    "为生成的 Next.js 前端安装依赖。",
                ),
            ),
            TemplateScaffoldCommand(
                command_id="frontend-build",
                stage="build",
                command="npm run build --prefix output/app/frontend",
                required=True,
                description="Build the generated Next.js application.",
                description_localized=localized_text(
                    "Build the generated Next.js application.",
                    "构建生成后的 Next.js 应用。",
                ),
            ),
            TemplateScaffoldCommand(
                command_id="supabase-apply",
                stage="runtime",
                command="supabase db push --workdir output/app/supabase",
                required=False,
                description="Apply planned Supabase migrations once the second template is runnable.",
                description_localized=localized_text(
                    "Apply planned Supabase migrations once the second template is runnable.",
                    "第二模板可运行后，应用规划中的 Supabase migration。",
                ),
            ),
        ),
        notes=(
            "The second template keeps the same output/app root for compatibility with the control plane.",
            "App Router and Supabase config are treated as the minimum golden layout before code generation begins.",
        ),
        notes_localized=(
            localized_text(
                "The second template keeps the same output/app root for compatibility with the control plane.",
                "第二模板沿用同样的 output/app 根目录，以保持与控制平面的兼容。",
            ),
            localized_text(
                "App Router and Supabase config are treated as the minimum golden layout before code generation begins.",
                "在真正开始代码生成前，App Router 与 Supabase 配置被视为最小 golden layout。",
            ),
        ),
    ),
}


def list_template_scaffold_contracts() -> list[TemplateScaffoldContract]:
    return list(_SCAFFOLD_CONTRACTS.values())


def get_template_scaffold_contract(template_id: str) -> TemplateScaffoldContract | None:
    return _SCAFFOLD_CONTRACTS.get(template_id)
