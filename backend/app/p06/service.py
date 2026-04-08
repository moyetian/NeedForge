from __future__ import annotations

import compileall
import json
from pathlib import Path
from typing import Any

from ..localization import LocalizedText, localized_text, localized_text_list
from ..models import ArtifactRecord
from ..store import ControlPlaneStore, utc_now
from ..template_gate import ensure_template_generation_enabled
from ..template_scaffold import get_template_scaffold_contract
from .contracts import (
    VALIDATION_REPORT_SCHEMA_NAME,
    VALIDATION_REPORT_SCHEMA_VERSION,
    ScaffoldManifest,
    ValidationCheck,
)


class ScaffoldBuilderService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def generate_scaffold(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        template = ensure_template_generation_enabled(run, phase_name="P06 scaffold generation")

        prd_payload, prd_artifact = self._load_artifact(run_id, phase_name="P05", artifact_name="prd")
        feature_map_payload, feature_map_artifact = self._load_artifact(run_id, phase_name="P05", artifact_name="feature-map")

        if prd_payload.get("scope_status") != "confirmed" or feature_map_payload.get("scope_status") != "confirmed":
            raise RuntimeError("P06 requires confirmed P05 scope artifacts")

        scaffold_root = self.store.root / "data" / "runs" / run_id / "output" / "app"
        frontend_root = scaffold_root / "frontend"
        backend_root = scaffold_root / "backend"
        backend_app_root = backend_root / "app"

        manifest = self._build_manifest(run_id, template.template_id, prd_payload, feature_map_payload)
        files = self._render_files(manifest)
        for relative_path, content in files.items():
            path = scaffold_root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        checks = self._run_static_checks(scaffold_root, backend_app_root, frontend_root, manifest)
        validation_payload = self._build_validation_payload(
            run_id=run_id,
            prd_artifact=prd_artifact,
            feature_map_artifact=feature_map_artifact,
            scaffold_root=scaffold_root,
            checks=checks,
        )

        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P06",
            message="P06 scaffold generation started.",
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P06",
            status="running",
            detail={
                "mode": "deterministic-template",
                "output_root": str(scaffold_root.relative_to(self.store.root)),
                "included_feature_ids": manifest.included_feature_ids,
            },
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P06",
            artifact_name="validation-report",
            format_name="json",
            content=validation_payload,
            schema_name=VALIDATION_REPORT_SCHEMA_NAME,
            schema_version=VALIDATION_REPORT_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P06",
            artifact_name="validation-report",
            format_name="md",
            content=self._render_validation_markdown(validation_payload),
            schema_name=VALIDATION_REPORT_SCHEMA_NAME,
            schema_version=VALIDATION_REPORT_SCHEMA_VERSION,
        )
        self.store.set_phase_status(
            run_id,
            phase_name="P06",
            status="completed",
            detail={
                "mode": "deterministic-template",
                "output_root": str(scaffold_root.relative_to(self.store.root)),
                "included_feature_ids": manifest.included_feature_ids,
                "artifacts": ["validation-report"],
            },
        )
        self.store.transition_run(
            run_id,
            status="running",
            current_phase="P06",
            message="P06 scaffold generation completed.",
        )
        return self.store.get_run_detail(run_id).to_dict()

    def _load_artifact(self, run_id: str, phase_name: str, artifact_name: str) -> tuple[dict[str, Any], ArtifactRecord]:
        detail = self.store.get_run_detail(run_id)
        artifacts = [
            artifact
            for artifact in detail.artifacts
            if artifact.phase_name == phase_name and artifact.artifact_name == artifact_name and artifact.format == "json"
        ]
        if not artifacts:
            raise RuntimeError(f"P06 requires {phase_name} {artifact_name}.json")
        artifact = artifacts[-1]
        payload = json.loads((self.store.root / artifact.path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise RuntimeError(f"{artifact_name} artifact must be a JSON object")
        return payload, artifact

    def _build_manifest(
        self,
        run_id: str,
        template_id: str,
        prd_payload: dict[str, Any],
        feature_map_payload: dict[str, Any],
    ) -> ScaffoldManifest:
        scaffold_contract = get_template_scaffold_contract(template_id)
        if scaffold_contract is None:
            raise RuntimeError(f"missing scaffold contract for template `{template_id}`")
        selected_opportunity = prd_payload["selected_opportunity"]
        included_features = [
            feature["feature_id"]
            for feature in feature_map_payload["features"]
            if feature["status"] == "included"
        ]
        blocked_features = [
            feature["feature_id"]
            for feature in feature_map_payload["features"]
            if feature["status"] == "blocked"
        ]
        evidence_ids = sorted(
            {
                evidence_id
                for feature in feature_map_payload["features"]
                for evidence_id in feature.get("evidence_ids", [])
            }
        )
        return ScaffoldManifest(
            template_id=template_id,
            scaffold_contract_id=scaffold_contract.contract_id,
            run_id=run_id,
            selected_opportunity_id=selected_opportunity["opportunity_id"],
            product_name=prd_payload["document"]["product_name"],
            product_name_localized=self._localized_from_payload(prd_payload["document"], "product_name"),
            product_thesis=prd_payload["document"]["product_thesis"],
            product_thesis_localized=self._localized_from_payload(prd_payload["document"], "product_thesis"),
            included_feature_ids=included_features,
            blocked_feature_ids=blocked_features,
            excluded_feature_ids=list(feature_map_payload.get("excluded_feature_ids", [])),
            evidence_ids=evidence_ids,
            required_env_vars=(
                ["NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY"]
                if template_id == "nextjs-supabase"
                else []
            ),
            supabase_features=(
                ["browser-client", "server-client", "migration-stub"]
                if template_id == "nextjs-supabase"
                else []
            ),
            guardrails=list(feature_map_payload.get("template_guardrails", [])),
            guardrails_localized=self._localized_list_from_payload(feature_map_payload, "template_guardrails"),
        )

    def _render_files(self, manifest: ScaffoldManifest) -> dict[str, str]:
        if manifest.template_id == "nextjs-supabase":
            return self._render_nextjs_supabase_files(manifest)

        manifest_json = json.dumps(manifest.to_dict(), indent=2) + "\n"
        entity = self._entity_labels(manifest.product_name)
        frontend_has_reminders = "feat_reminder_rules" in manifest.included_feature_ids
        reminder_input = ""
        if frontend_has_reminders:
            reminder_input = """\
            <input
              value={form.reminder_time}
              onChange={(event) => setForm((current) => ({ ...current, reminder_time: event.target.value }))}
              placeholder="08:30"
            />
"""

        app_tsx = f'''import {{ FormEvent, useEffect, useState }} from "react";
import "./styles.css";

type Locale = "en" | "zh";

type Manifest = {{
  template_id: string;
  scaffold_contract_id: string;
  selected_opportunity_id: string;
  product_name: string;
  product_name_localized: {{ en: string; zh: string }};
  product_thesis: string;
  product_thesis_localized: {{ en: string; zh: string }};
  included_feature_ids: string[];
}};

type Habit = {{
  id: string;
  name: string;
  cadence: string;
  reminder_time: string | null;
  active: boolean;
  checkins: number;
  latest_outcome: string | null;
  needs_recovery: boolean;
}};

const defaultForm = {{
  name: "",
  cadence: "daily",
  reminder_time: ""
}};

const localeStorageKey = "generated-app-locale";

const copy = {{
  en: {{
    eyebrow: "Generated Scaffold",
    createTitle: "Create {entity["en_singular_title"]}",
    addLabel: "Add {entity["en_singular_title"]}",
    listTitle: "{entity["en_plural_title"]}",
    placeholder: "{entity["en_placeholder"]}",
    needsRecovery: "Needs recovery",
    checkIn: "Check In",
    archive: "Archive",
    resume: "Resume",
    loading: "Loading..."
  }},
  zh: {{
    eyebrow: "生成脚手架",
    createTitle: "创建{entity["zh_singular_title"]}",
    addLabel: "添加{entity["zh_singular_title"]}",
    listTitle: "{entity["zh_plural_title"]}",
    placeholder: "{entity["zh_placeholder"]}",
    needsRecovery: "需要恢复",
    checkIn: "打卡",
    archive: "归档",
    resume: "恢复",
    loading: "加载中..."
  }}
}} as const;

function selectInitialLocale(): Locale {{
  if (typeof window === "undefined") {{
    return "zh";
  }}

  const saved = window.localStorage.getItem(localeStorageKey);
  if (saved === "en" || saved === "zh") {{
    return saved;
  }}

  return window.navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en";
}}

export default function App() {{
  const [locale, setLocale] = useState<Locale>(selectInitialLocale);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [habits, setHabits] = useState<Habit[]>([]);
  const [form, setForm] = useState(defaultForm);

  useEffect(() => {{
    if (typeof window !== "undefined") {{
      window.localStorage.setItem(localeStorageKey, locale);
    }}
  }}, [locale]);

  async function refresh() {{
    const [manifestResponse, habitsResponse] = await Promise.all([
      fetch("/api/manifest"),
      fetch("/api/habits")
    ]);
    const manifestPayload = await manifestResponse.json();
    const habitsPayload = await habitsResponse.json();
    setManifest(manifestPayload);
    setHabits(habitsPayload.items);
  }}

  useEffect(() => {{
    void refresh();
  }}, []);

  const current = copy[locale];
  const productName = manifest
    ? locale === "zh"
      ? manifest.product_name_localized.zh
      : manifest.product_name_localized.en
    : current.loading;
  const productThesis = manifest
    ? locale === "zh"
      ? manifest.product_thesis_localized.zh
      : manifest.product_thesis_localized.en
    : "";

  async function createHabit(event: FormEvent<HTMLFormElement>) {{
    event.preventDefault();
    await fetch("/api/habits", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify(form)
    }});
    setForm(defaultForm);
    await refresh();
  }}

  async function checkIn(habitId: string) {{
    await fetch(`/api/habits/${{habitId}}/checkins`, {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ outcome: "completed" }})
    }});
    await refresh();
  }}

  async function toggleHabit(habitId: string, active: boolean) {{
    await fetch(`/api/habits/${{habitId}}/${{active ? "archive" : "resume"}}`, {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{}})
    }});
    await refresh();
  }}

  return (
    <div className="app-shell">
      <header className="hero">
        <div className="hero-head">
          <div>
            <p className="eyebrow">{{current.eyebrow}}</p>
            <h1>{{productName}}</h1>
            <p className="lede">{{productThesis}}</p>
          </div>
          <div className="toolbar">
            <div className="locale-switch">
              <button
                className={{`locale-button ${{locale === "zh" ? "locale-button-active" : ""}}`}}
                type="button"
                onClick={{() => setLocale("zh")}}
              >
                中文
              </button>
              <button
                className={{`locale-button ${{locale === "en" ? "locale-button-active" : ""}}`}}
                type="button"
                onClick={{() => setLocale("en")}}
              >
                EN
              </button>
            </div>
          </div>
        </div>
        <div className="feature-chip-row">
          {{manifest?.included_feature_ids.map((featureId) => (
            <span className="feature-chip" key={{featureId}}>
              {{featureId}}
            </span>
          ))}}
        </div>
      </header>

      <main className="grid">
        <section className="panel">
          <h2>{{current.createTitle}}</h2>
          <form className="habit-form" onSubmit={{createHabit}}>
            <input
              value={{form.name}}
              onChange={{(event) => setForm((current) => ({{ ...current, name: event.target.value }}))}}
              placeholder={{current.placeholder}}
              required
            />
            <input
              value={{form.cadence}}
              onChange={{(event) => setForm((current) => ({{ ...current, cadence: event.target.value }}))}}
              placeholder="daily"
            />
{reminder_input}
            <button type="submit">{{current.addLabel}}</button>
          </form>
        </section>

        <section className="panel panel-wide">
          <h2>{{current.listTitle}}</h2>
          <div className="habit-list">
            {{habits.map((habit) => (
              <article className="habit-card" key={{habit.id}}>
                <div className="habit-row">
                  <div>
                    <strong>{{habit.name}}</strong>
                    <p>{{habit.cadence}} · {{locale === "zh" ? `${{habit.checkins}} 次记录` : `${{habit.checkins}} check-ins`}}</p>
                    {{habit.needs_recovery ? <span className="status warning">{{current.needsRecovery}}</span> : null}}
                  </div>
                  <div className="button-row">
                    <button type="button" onClick={{() => void checkIn(habit.id)}}>{{current.checkIn}}</button>
                    <button type="button" onClick={{() => void toggleHabit(habit.id, habit.active)}}>
                      {{habit.active ? current.archive : current.resume}}
                    </button>
                  </div>
                </div>
              </article>
            ))}}
          </div>
        </section>
      </main>
    </div>
  );
}}
'''

        backend_main = f'''from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "scaffold.sqlite3"
MANIFEST_PATH = ROOT / "app-manifest.json"

app = FastAPI(title="{manifest.product_name}", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS habits (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                cadence TEXT NOT NULL,
                reminder_time TEXT,
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS checkins (
                id TEXT PRIMARY KEY,
                habit_id TEXT NOT NULL,
                occurred_on TEXT NOT NULL,
                outcome TEXT NOT NULL,
                FOREIGN KEY (habit_id) REFERENCES habits(id)
            );
            """
        )
        existing = connection.execute("SELECT COUNT(*) AS count FROM habits").fetchone()
        if existing and existing["count"] == 0:
            connection.execute(
                "INSERT INTO habits (id, name, cadence, reminder_time, active) VALUES (?, ?, ?, ?, ?)",
                ("habit_seed_primary", "{entity["en_seed_name"]}", "daily", "08:30", 1),
            )


init_db()


@app.get("/health")
def health() -> dict[str, str]:
    return {{"status": "ok"}}


@app.get("/api/manifest")
def manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


@app.get("/api/habits")
def list_habits() -> dict[str, list[dict]]:
    with connect() as connection:
        habits = connection.execute(
            """
            SELECT habits.*, COUNT(checkins.id) AS checkins,
                   MAX(checkins.outcome) AS latest_outcome
            FROM habits
            LEFT JOIN checkins ON checkins.habit_id = habits.id
            GROUP BY habits.id
            ORDER BY habits.active DESC, habits.name ASC
            """
        ).fetchall()
    items = []
    for row in habits:
        items.append(
            {{
                "id": row["id"],
                "name": row["name"],
                "cadence": row["cadence"],
                "reminder_time": row["reminder_time"],
                "active": bool(row["active"]),
                "checkins": int(row["checkins"] or 0),
                "latest_outcome": row["latest_outcome"],
                "needs_recovery": bool(row["active"]) and int(row["checkins"] or 0) == 0,
            }}
        )
    return {{"items": items}}


@app.post("/api/habits")
def create_habit(payload: dict) -> dict:
    habit_id = f"habit_{{uuid4().hex[:12]}}"
    with connect() as connection:
        connection.execute(
            "INSERT INTO habits (id, name, cadence, reminder_time, active) VALUES (?, ?, ?, ?, ?)",
            (
                habit_id,
                str(payload.get("name", "")).strip(),
                str(payload.get("cadence", "daily")).strip() or "daily",
                str(payload.get("reminder_time", "")).strip() or None,
                1,
            ),
        )
    return {{"id": habit_id}}


@app.put("/api/habits/{{habit_id}}")
def update_habit(habit_id: str, payload: dict) -> dict:
    with connect() as connection:
        connection.execute(
            "UPDATE habits SET name = ?, cadence = ?, reminder_time = ? WHERE id = ?",
            (
                str(payload.get("name", "")).strip(),
                str(payload.get("cadence", "daily")).strip() or "daily",
                str(payload.get("reminder_time", "")).strip() or None,
                habit_id,
            ),
        )
    return {{"id": habit_id}}


@app.post("/api/habits/{{habit_id}}/archive")
def archive_habit(habit_id: str) -> dict:
    with connect() as connection:
        connection.execute("UPDATE habits SET active = 0 WHERE id = ?", (habit_id,))
    return {{"id": habit_id, "active": False}}


@app.post("/api/habits/{{habit_id}}/resume")
def resume_habit(habit_id: str) -> dict:
    with connect() as connection:
        connection.execute("UPDATE habits SET active = 1 WHERE id = ?", (habit_id,))
    return {{"id": habit_id, "active": True}}


@app.post("/api/habits/{{habit_id}}/checkins")
def create_checkin(habit_id: str, payload: dict) -> dict:
    checkin_id = f"chk_{{uuid4().hex[:12]}}"
    with connect() as connection:
        connection.execute(
            "INSERT INTO checkins (id, habit_id, occurred_on, outcome) VALUES (?, ?, ?, ?)",
            (
                checkin_id,
                habit_id,
                str(payload.get("occurred_on", date.today().isoformat())),
                str(payload.get("outcome", "completed")),
            ),
        )
    return {{"id": checkin_id}}
'''

        styles = """\
:root {
  font-family: "IBM Plex Sans", sans-serif;
  color: #162028;
  background: linear-gradient(145deg, #f8efe6 0%, #e3ecf3 52%, #d9ebe1 100%);
}

body {
  margin: 0;
}

.app-shell {
  width: min(1120px, calc(100vw - 32px));
  margin: 0 auto;
  padding: 32px 0 48px;
}

.hero {
  margin-bottom: 24px;
}

.hero-head,
.toolbar,
.locale-switch {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hero-head {
  justify-content: space-between;
  flex-wrap: wrap;
}

.locale-switch {
  padding: 4px;
  border-radius: 999px;
  background: rgba(21, 35, 48, 0.08);
}

.locale-button {
  border: none;
  background: transparent;
  color: #214955;
  border-radius: 999px;
  padding: 8px 12px;
  font-weight: 700;
}

.locale-button-active {
  background: #165968;
  color: white;
}

.eyebrow {
  text-transform: uppercase;
  letter-spacing: 0.14em;
  font-size: 0.72rem;
  color: #8a4a2f;
  margin: 0 0 8px;
}

.lede {
  max-width: 720px;
}

.grid {
  display: grid;
  gap: 20px;
}

.panel {
  background: rgba(255, 255, 255, 0.8);
  border-radius: 24px;
  padding: 24px;
  box-shadow: 0 16px 36px rgba(21, 35, 48, 0.08);
}

.panel-wide {
  grid-column: 1 / -1;
}

.habit-form,
.habit-list {
  display: grid;
  gap: 12px;
}

input,
button {
  font: inherit;
}

input {
  border-radius: 14px;
  border: 1px solid rgba(21, 35, 48, 0.12);
  padding: 12px 14px;
}

button {
  border: none;
  border-radius: 14px;
  padding: 12px 16px;
  background: #165968;
  color: white;
}

.habit-card {
  border: 1px solid rgba(21, 35, 48, 0.08);
  border-radius: 18px;
  padding: 16px;
  background: rgba(255, 255, 255, 0.7);
}

.habit-row,
.button-row,
.feature-chip-row {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: space-between;
}

.feature-chip,
.status {
  border-radius: 999px;
  padding: 6px 10px;
  background: rgba(21, 35, 48, 0.08);
}

.status.warning {
  background: rgba(214, 146, 24, 0.18);
}
"""

        return {
            "README.md": (
                f"# {manifest.product_name}\n\n"
                f"中文名: {manifest.product_name_localized.zh}\n\n"
                f"Generated from NeedForge run `{manifest.run_id}`.\n"
                f"由 NeedForge 运行 `{manifest.run_id}` 生成。\n"
            ),
            "app-manifest.json": manifest_json,
            "backend/pyproject.toml": '''[build-system]
requires = ["setuptools>=69.0"]
build-backend = "setuptools.build_meta"

[project]
name = "generated-app-backend"
version = "1.0.0"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.111,<1.0",
  "uvicorn[standard]>=0.30,<1.0",
]

[tool.setuptools.packages.find]
where = ["."]
include = ["app*"]
''',
            "backend/app/__init__.py": '"""Generated backend app."""\n',
            "backend/app/main.py": backend_main,
            "frontend/package.json": '''{
  "name": "generated-app-frontend",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "react": "^18.3.1",
    "react-dom": "^18.3.1"
  },
  "devDependencies": {
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "@vitejs/plugin-react": "^4.3.4",
    "typescript": "^5.6.3",
    "vite": "^5.4.10"
  }
}
''',
            "frontend/tsconfig.json": '''{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "allowJs": false,
    "skipLibCheck": true,
    "esModuleInterop": true,
    "allowSyntheticDefaultImports": true,
    "strict": true,
    "forceConsistentCasingInFileNames": true,
    "module": "ESNext",
    "moduleResolution": "Node",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx"
  },
  "include": ["src"],
  "references": [{ "path": "./tsconfig.node.json" }]
}
''',
            "frontend/tsconfig.node.json": '''{
  "compilerOptions": {
    "composite": true,
    "skipLibCheck": true,
    "module": "ESNext",
    "moduleResolution": "Node",
    "allowSyntheticDefaultImports": true
  },
  "include": ["vite.config.ts"]
}
''',
            "frontend/vite.config.ts": '''import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000"
    }
  }
});
''',
            "frontend/index.html": """<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Generated Habit Tracker</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
""",
            "frontend/src/vite-env.d.ts": '/// <reference types="vite/client" />\n',
            "frontend/src/main.tsx": """import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
""",
            "frontend/src/App.tsx": app_tsx,
            "frontend/src/styles.css": styles,
        }

    def _render_nextjs_supabase_files(self, manifest: ScaffoldManifest) -> dict[str, str]:
        manifest_json = json.dumps(manifest.to_dict(), indent=2) + "\n"
        entity = self._entity_labels(manifest.product_name)
        component_name = entity["en_singular_title"]
        tracker_shell = f'''\
"use client";

import {{ useEffect, useMemo, useState, type FormEvent }} from "react";

type Manifest = {{
  template_id: string;
  scaffold_contract_id: string;
  product_name: string;
  product_name_localized: {{ en: string; zh: string }};
  product_thesis: string;
  product_thesis_localized: {{ en: string; zh: string }};
  included_feature_ids: string[];
  required_env_vars: string[];
  supabase_features: string[];
}};

type Locale = "en" | "zh";

type TrackerItem = {{
  id: string;
  name: string;
  cadence: string;
  active: boolean;
  checkins: number;
}};

const STORAGE_KEY = "needforge-nextjs-supabase-preview";

const copy = {{
  en: {{
    createLabel: "Create {component_name}",
    listLabel: "{entity["en_plural_title"]}",
    thesisLabel: "Product Thesis",
    filterAll: "All",
    filterActive: "Active",
    filterArchived: "Archived",
    addButton: "Add Item",
    checkIn: "Check In",
    archive: "Archive",
    resume: "Resume",
    statsLabel: "Total Check-ins",
    envLabel: "Required Env Vars",
    supabaseLabel: "Supabase Preview Surfaces",
  }},
  zh: {{
    createLabel: "创建{entity["zh_singular_title"]}",
    listLabel: "{entity["zh_plural_title"]}",
    thesisLabel: "产品主张",
    filterAll: "全部",
    filterActive: "启用中",
    filterArchived: "已归档",
    addButton: "添加项目",
    checkIn: "记录一次",
    archive: "归档",
    resume: "恢复",
    statsLabel: "累计记录",
    envLabel: "必需环境变量",
    supabaseLabel: "Supabase 预览面",
  }}
}} as const;

function seedItems(): TrackerItem[] {{
  return [
    {{
      id: "seed-primary",
      name: "{entity["en_seed_name"]}",
      cadence: "daily",
      active: true,
      checkins: 0,
    }},
  ];
}}

export function TrackerShell({{ manifest }}: {{ manifest: Manifest }}) {{
  const [locale, setLocale] = useState<Locale>("zh");
  const [items, setItems] = useState<TrackerItem[]>(seedItems);
  const [name, setName] = useState("");
  const [cadence, setCadence] = useState("daily");
  const [filter, setFilter] = useState<"all" | "active" | "archived">("all");

  useEffect(() => {{
    if (typeof window === "undefined") {{
      return;
    }}
    const savedLocale = window.localStorage.getItem("needforge-locale");
    if (savedLocale === "en" || savedLocale === "zh") {{
      setLocale(savedLocale);
    }}
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {{
      return;
    }}
    try {{
      const parsed = JSON.parse(raw) as TrackerItem[];
      if (Array.isArray(parsed) && parsed.length) {{
        setItems(parsed);
      }}
    }} catch {{
      // Ignore corrupted preview state.
    }}
  }}, []);

  useEffect(() => {{
    if (typeof window === "undefined") {{
      return;
    }}
    window.localStorage.setItem("needforge-locale", locale);
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  }}, [items, locale]);

  const current = copy[locale];
  const visibleItems = useMemo(() => {{
    if (filter === "active") {{
      return items.filter((item) => item.active);
    }}
    if (filter === "archived") {{
      return items.filter((item) => !item.active);
    }}
    return items;
  }}, [filter, items]);
  const totalCheckins = useMemo(() => items.reduce((sum, item) => sum + item.checkins, 0), [items]);
  const productName = locale === "zh" ? manifest.product_name_localized.zh : manifest.product_name_localized.en;
  const productThesis = locale === "zh" ? manifest.product_thesis_localized.zh : manifest.product_thesis_localized.en;

  function addItem(event: FormEvent<HTMLFormElement>) {{
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {{
      return;
    }}
    setItems((currentItems) => [
      {{
        id: `item-${{crypto.randomUUID()}}`,
        name: trimmed,
        cadence,
        active: true,
        checkins: 0,
      }},
      ...currentItems,
    ]);
    setName("");
    setCadence("daily");
  }}

  function updateItem(itemId: string, updater: (item: TrackerItem) => TrackerItem) {{
    setItems((currentItems) => currentItems.map((item) => (item.id === itemId ? updater(item) : item)));
  }}

  return (
    <main className="shell">
      <section className="hero">
        <div>
          <p className="eyebrow">Next.js + Supabase Preview</p>
          <h1>{{productName}}</h1>
          <p className="lede">{{productThesis}}</p>
        </div>
        <div className="locale-switch">
          <button type="button" className={{locale === "zh" ? "locale-active" : ""}} onClick={{() => setLocale("zh")}}>中文</button>
          <button type="button" className={{locale === "en" ? "locale-active" : ""}} onClick={{() => setLocale("en")}}>EN</button>
        </div>
      </section>

      <section className="meta-grid">
        <article className="panel">
          <h2>{{current.statsLabel}}</h2>
          <strong className="big-number">{{totalCheckins}}</strong>
          <p>{{manifest.included_feature_ids.join(", ")}}</p>
        </article>
        <article className="panel">
          <h2>{{current.envLabel}}</h2>
          <ul>
            {{manifest.required_env_vars.map((item) => <li key={{item}}>{{item}}</li>)}}
          </ul>
        </article>
        <article className="panel">
          <h2>{{current.supabaseLabel}}</h2>
          <ul>
            {{manifest.supabase_features.map((item) => <li key={{item}}>{{item}}</li>)}}
          </ul>
        </article>
      </section>

      <section className="workspace">
        <article className="panel">
          <h2>{{current.createLabel}}</h2>
          <form className="stack" onSubmit={{addItem}}>
            <input value={{name}} onChange={{(event) => setName(event.target.value)}} placeholder={{current.createLabel}} required />
            <input value={{cadence}} onChange={{(event) => setCadence(event.target.value)}} placeholder="daily" />
            <button type="submit">{{current.addButton}}</button>
          </form>
        </article>

        <article className="panel">
          <div className="panel-head">
            <h2>{{current.listLabel}}</h2>
            <div className="chip-row">
              <button type="button" className={{filter === "all" ? "chip chip-active" : "chip"}} onClick={{() => setFilter("all")}}>{{current.filterAll}}</button>
              <button type="button" className={{filter === "active" ? "chip chip-active" : "chip"}} onClick={{() => setFilter("active")}}>{{current.filterActive}}</button>
              <button type="button" className={{filter === "archived" ? "chip chip-active" : "chip"}} onClick={{() => setFilter("archived")}}>{{current.filterArchived}}</button>
            </div>
          </div>
          <div className="stack">
            {{visibleItems.map((item) => (
              <div className="item-card" key={{item.id}}>
                <div>
                  <strong>{{item.name}}</strong>
                  <p>{{item.cadence}} · {{item.checkins}} check-ins</p>
                </div>
                <div className="button-row">
                  <button type="button" onClick={{() => updateItem(item.id, (currentItem) => ({{ ...currentItem, checkins: currentItem.checkins + 1 }}))}}>
                    {{current.checkIn}}
                  </button>
                  <button
                    type="button"
                    onClick={{() => updateItem(item.id, (currentItem) => ({{ ...currentItem, active: !currentItem.active }}))}}
                  >
                    {{item.active ? current.archive : current.resume}}
                  </button>
                </div>
              </div>
            ))}}
          </div>
        </article>
      </section>
    </main>
  );
}}
'''
        page_tsx = '''\
import { promises as fs } from "node:fs";
import path from "node:path";

import { TrackerShell } from "../components/tracker-shell";

async function loadManifest() {
  const manifestPath = path.join(process.cwd(), "..", "app-manifest.json");
  const raw = await fs.readFile(manifestPath, "utf-8");
  return JSON.parse(raw);
}

export default async function Page() {
  const manifest = await loadManifest();
  return <TrackerShell manifest={manifest} />;
}
'''
        layout_tsx = f'''\
import "./globals.css";
import type {{ Metadata }} from "next";

export const metadata: Metadata = {{
  title: "{manifest.product_name}",
  description: "{manifest.product_thesis}",
}};

export default function RootLayout({{ children }}: {{ children: React.ReactNode }}) {{
  return (
    <html lang="en">
      <body>{{children}}</body>
    </html>
  );
}}
'''
        globals_css = """\
:root {
  color-scheme: light;
  font-family: "Space Grotesk", "IBM Plex Sans", sans-serif;
  background: linear-gradient(145deg, #f4ede2 0%, #dceaf0 50%, #d7eadf 100%);
  color: #152330;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  min-height: 100vh;
}

button,
input {
  font: inherit;
}

.shell {
  width: min(1120px, calc(100vw - 32px));
  margin: 0 auto;
  padding: 32px 0 48px;
}

.hero,
.meta-grid,
.workspace,
.panel-head,
.chip-row,
.button-row,
.locale-switch {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.hero,
.panel-head {
  justify-content: space-between;
  align-items: center;
}

.meta-grid,
.workspace {
  align-items: stretch;
  margin-top: 20px;
}

.meta-grid > *,
.workspace > * {
  flex: 1 1 280px;
}

.panel {
  background: rgba(255, 255, 255, 0.82);
  border-radius: 24px;
  padding: 24px;
  box-shadow: 0 18px 40px rgba(21, 35, 48, 0.08);
}

.stack {
  display: grid;
  gap: 12px;
}

.eyebrow {
  margin: 0 0 8px;
  text-transform: uppercase;
  letter-spacing: 0.14em;
  font-size: 0.75rem;
  color: #8a4a2f;
}

.lede {
  max-width: 720px;
}

.big-number {
  display: block;
  font-size: 2.4rem;
  margin-bottom: 8px;
}

.locale-switch,
.chip {
  border-radius: 999px;
}

.locale-switch {
  padding: 4px;
  background: rgba(21, 35, 48, 0.08);
}

.locale-switch button,
.chip {
  border: none;
  background: transparent;
  padding: 8px 12px;
}

.locale-active,
.chip-active,
.stack button,
.button-row button {
  background: #165968;
  color: white;
}

input {
  border-radius: 14px;
  border: 1px solid rgba(21, 35, 48, 0.12);
  padding: 12px 14px;
  background: white;
}

.item-card {
  border: 1px solid rgba(21, 35, 48, 0.08);
  border-radius: 18px;
  padding: 16px;
  background: rgba(255, 255, 255, 0.74);
}
"""
        return {
            "README.md": (
                f"# {manifest.product_name}\n\n"
                f"Template: {manifest.template_id}\n"
                f"Scaffold Contract: {manifest.scaffold_contract_id}\n\n"
                f"Generated from NeedForge run `{manifest.run_id}` using the Next.js + Supabase preview template.\n"
            ),
            "app-manifest.json": manifest_json,
            "frontend/package.json": '''{
  "name": "generated-nextjs-supabase-frontend",
  "private": true,
  "version": "0.1.0",
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start"
  },
  "dependencies": {
    "@supabase/supabase-js": "^2.56.0",
    "next": "^14.2.0",
    "react": "^18.3.1",
    "react-dom": "^18.3.1"
  },
  "devDependencies": {
    "@types/node": "^22.8.0",
    "@types/react": "^18.3.12",
    "@types/react-dom": "^18.3.1",
    "typescript": "^5.6.3"
  }
}
''',
            "frontend/tsconfig.json": '''{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["dom", "dom.iterable", "es2022"],
    "allowJs": false,
    "skipLibCheck": true,
    "strict": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [{ "name": "next" }]
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx"],
  "exclude": ["node_modules"]
}
''',
            "frontend/next-env.d.ts": '/// <reference types="next" />\n/// <reference types="next/image-types/global" />\n',
            "frontend/next.config.mjs": "/** @type {import('next').NextConfig} */\nconst nextConfig = {};\n\nexport default nextConfig;\n",
            "frontend/app/layout.tsx": layout_tsx,
            "frontend/app/page.tsx": page_tsx,
            "frontend/app/globals.css": globals_css,
            "frontend/components/tracker-shell.tsx": tracker_shell,
            "frontend/lib/supabase/client.ts": '''\
import { createClient } from "@supabase/supabase-js";

export function createBrowserSupabaseClient() {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "https://placeholder.supabase.co";
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "public-anon-key-placeholder";
  return createClient(url, anonKey, { auth: { persistSession: false } });
}
''',
            "frontend/lib/supabase/server.ts": '''\
import { createClient } from "@supabase/supabase-js";

export function createServerSupabaseClient() {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "https://placeholder.supabase.co";
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "public-anon-key-placeholder";
  return createClient(url, anonKey, { auth: { persistSession: false } });
}
''',
            "frontend/.env.example": "\n".join(f"{item}=replace-me" for item in manifest.required_env_vars) + "\n",
            "supabase/config.toml": '''\
[project]
id = "needforge-preview"

[api]
enabled = true
port = 54321

[db]
port = 54322
''',
            "supabase/migrations/0001_initial.sql": f'''\
create table if not exists tracker_items (
  id uuid primary key,
  name text not null,
  cadence text not null default 'daily',
  active boolean not null default true,
  checkins integer not null default 0
);

comment on table tracker_items is 'Preview migration for {manifest.product_name}.';
''',
        }

    def _entity_labels(self, product_name: str) -> dict[str, str]:
        lowered = product_name.lower()
        if "goal" in lowered:
            return {
                "en_singular_title": "Goal",
                "en_plural_title": "Goals",
                "en_placeholder": "First goal",
                "en_seed_name": "First Goal",
                "zh_singular_title": "目标",
                "zh_plural_title": "目标",
                "zh_placeholder": "第一个目标",
                "zh_seed_name": "第一个目标",
                "zh_product_label": "目标追踪器",
            }
        if "routine" in lowered:
            return {
                "en_singular_title": "Routine",
                "en_plural_title": "Routines",
                "en_placeholder": "Morning routine",
                "en_seed_name": "Morning Routine",
                "zh_singular_title": "日常项",
                "zh_plural_title": "日常项",
                "zh_placeholder": "晨间日常",
                "zh_seed_name": "晨间日常",
                "zh_product_label": "日常追踪器",
            }
        if "habit" in lowered:
            return {
                "en_singular_title": "Habit",
                "en_plural_title": "Habits",
                "en_placeholder": "Morning habit",
                "en_seed_name": "Morning Habit",
                "zh_singular_title": "习惯",
                "zh_plural_title": "习惯",
                "zh_placeholder": "晨间习惯",
                "zh_seed_name": "晨间习惯",
                "zh_product_label": "习惯追踪器",
            }
        return {
            "en_singular_title": "Item",
            "en_plural_title": "Items",
            "en_placeholder": "First item",
            "en_seed_name": "First Item",
            "zh_singular_title": "项目",
            "zh_plural_title": "项目",
            "zh_placeholder": "第一个项目",
            "zh_seed_name": "第一个项目",
            "zh_product_label": "追踪器",
        }

    def _localized_from_payload(self, payload: dict[str, Any], field: str) -> LocalizedText:
        localized = payload.get(f"{field}_localized")
        if isinstance(localized, dict):
            return localized_text(
                str(localized.get("en", payload.get(field, ""))),
                str(localized.get("zh", payload.get(field, ""))),
            )
        fallback = str(payload.get(field, ""))
        return localized_text(fallback, fallback)

    def _localized_list_from_payload(self, payload: dict[str, Any], field: str) -> list[LocalizedText]:
        values = payload.get(field)
        localized_values = payload.get(f"{field}_localized")
        if isinstance(values, list) and isinstance(localized_values, list) and len(values) == len(localized_values):
            zh_values = [
                str(item.get("zh", values[index])) if isinstance(item, dict) else str(values[index])
                for index, item in enumerate(localized_values)
            ]
            return localized_text_list([str(item) for item in values], zh_values)
        if isinstance(values, list):
            return [localized_text(str(item), str(item)) for item in values]
        return []

    def _run_static_checks(
        self,
        scaffold_root: Path,
        backend_app_root: Path,
        frontend_root: Path,
        manifest: ScaffoldManifest,
    ) -> list[ValidationCheck]:
        checks: list[ValidationCheck] = []

        scaffold_contract = get_template_scaffold_contract(manifest.template_id)
        if scaffold_contract is None:
            raise RuntimeError(f"missing scaffold contract for template `{manifest.template_id}`")
        required_paths = [scaffold_root / relative_path for relative_path in scaffold_contract.required_paths]
        missing = [str(path.relative_to(scaffold_root)) for path in required_paths if not path.exists()]
        checks.append(
            ValidationCheck(
                name="required-files-present",
                name_localized=localized_text("Required Files Present", "必要文件存在"),
                status="passed" if not missing else "failed",
                detail="all scaffold files present" if not missing else f"missing: {', '.join(missing)}",
                detail_localized=localized_text(
                    "all scaffold files present" if not missing else f"missing: {', '.join(missing)}",
                    "所有脚手架文件均已生成。" if not missing else f"缺失文件: {', '.join(missing)}",
                ),
            )
        )

        if manifest.template_id == "nextjs-supabase":
            supabase_required = [
                scaffold_root / "supabase" / "config.toml",
                scaffold_root / "supabase" / "migrations" / "0001_initial.sql",
            ]
            supabase_missing = [str(path.relative_to(scaffold_root)) for path in supabase_required if not path.exists()]
            checks.append(
                ValidationCheck(
                    name="supabase-config-present",
                    name_localized=localized_text("Supabase Config Present", "Supabase 配置存在"),
                    status="passed" if not supabase_missing else "failed",
                    detail="preview supabase config files present" if not supabase_missing else f"missing: {', '.join(supabase_missing)}",
                    detail_localized=localized_text(
                        "preview supabase config files present" if not supabase_missing else f"missing: {', '.join(supabase_missing)}",
                        "预览版 Supabase 配置文件齐全。" if not supabase_missing else f"缺失文件: {', '.join(supabase_missing)}",
                    ),
                )
            )
            checks.append(
                ValidationCheck(
                    name="feature-manifest-sync",
                    name_localized=localized_text("Feature Manifest Sync", "功能清单同步"),
                    status="passed",
                    detail=f"{len(manifest.included_feature_ids)} included features and {len(manifest.blocked_feature_ids)} blocked features recorded.",
                    detail_localized=localized_text(
                        f"{len(manifest.included_feature_ids)} included features and {len(manifest.blocked_feature_ids)} blocked features recorded.",
                        f"已记录 {len(manifest.included_feature_ids)} 个纳入功能和 {len(manifest.blocked_feature_ids)} 个阻断功能。",
                    ),
                )
            )
            checks.append(
                ValidationCheck(
                    name="frontend-build",
                    name_localized=localized_text("Frontend Build", "前端构建"),
                    status="pending",
                    detail="Pending scripted Next.js build. Use the sample-run script or npm run build inside output/app/frontend.",
                    detail_localized=localized_text(
                        "Pending scripted Next.js build. Use the sample-run script or npm run build inside output/app/frontend.",
                        "待执行脚本化 Next.js 构建。可使用样例脚本或在 output/app/frontend 内执行 npm run build。",
                    ),
                )
            )
            checks.append(
                ValidationCheck(
                    name="release-gate-ready",
                    name_localized=localized_text("Release Gate Ready", "Release Gate 就绪"),
                    status="pending",
                    detail="Runtime smoke and release-gate baselines remain pending for the preview second template.",
                    detail_localized=localized_text(
                        "Runtime smoke and release-gate baselines remain pending for the preview second template.",
                        "预览版第二模板的 runtime smoke 与 release-gate baseline 仍待补齐。",
                    ),
                )
            )
            return checks

        compile_ok = compileall.compile_dir(str(backend_app_root), quiet=1)
        checks.append(
            ValidationCheck(
                name="backend-python-compile",
                name_localized=localized_text("Backend Python Compile", "后端 Python 编译"),
                status="passed" if compile_ok else "failed",
                detail="generated backend compiled successfully" if compile_ok else "compileall failed",
                detail_localized=localized_text(
                    "generated backend compiled successfully" if compile_ok else "compileall failed",
                    "生成后的后端代码编译成功。" if compile_ok else "compileall 执行失败。",
                ),
            )
        )

        checks.append(
            ValidationCheck(
                name="feature-manifest-sync",
                name_localized=localized_text("Feature Manifest Sync", "功能清单同步"),
                status="passed",
                detail=f"{len(manifest.included_feature_ids)} included features and {len(manifest.blocked_feature_ids)} blocked features recorded.",
                detail_localized=localized_text(
                    f"{len(manifest.included_feature_ids)} included features and {len(manifest.blocked_feature_ids)} blocked features recorded.",
                    f"已记录 {len(manifest.included_feature_ids)} 个纳入功能和 {len(manifest.blocked_feature_ids)} 个阻断功能。",
                ),
            )
        )

        checks.append(
            ValidationCheck(
                name="manual-runtime-smoke",
                name_localized=localized_text("Runtime Smoke", "运行验证"),
                status="pending",
                detail="Pending scripted runtime smoke. Use scripts/p07_runtime_smoke.py or POST /api/runs/{run_id}/runtime-smoke after P06.",
                detail_localized=localized_text(
                    "Pending scripted runtime smoke. Use scripts/p07_runtime_smoke.py or POST /api/runs/{run_id}/runtime-smoke after P06.",
                    "待执行脚本化运行验证。P06 完成后可使用 scripts/p07_runtime_smoke.py 或 POST /api/runs/{run_id}/runtime-smoke。",
                ),
            )
        )
        return checks

    def _build_validation_payload(
        self,
        run_id: str,
        prd_artifact: ArtifactRecord,
        feature_map_artifact: ArtifactRecord,
        scaffold_root: Path,
        checks: list[ValidationCheck],
    ) -> dict[str, Any]:
        return {
            "schema": VALIDATION_REPORT_SCHEMA_NAME,
            "schema_version": VALIDATION_REPORT_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "output_root": str(scaffold_root.relative_to(self.store.root)),
            "source_artifacts": [
                {
                    "phase": prd_artifact.phase_name,
                    "artifact_name": prd_artifact.artifact_name,
                    "path": prd_artifact.path,
                },
                {
                    "phase": feature_map_artifact.phase_name,
                    "artifact_name": feature_map_artifact.artifact_name,
                    "path": feature_map_artifact.path,
                },
            ],
            "checks": [check.to_dict() for check in checks],
        }

    def _render_validation_markdown(self, payload: dict[str, Any]) -> str:
        checks_md = "\n".join(
            (
                f"- `{item['name']}` `{item['status']}`\n"
                f"  EN: {item['detail_localized']['en']}\n"
                f"  ZH: {item['detail_localized']['zh']}"
            )
            for item in payload["checks"]
        )
        return f"""# Validation Report / 验证报告

- Run ID: `{payload["run_id"]}`
- Generated At: `{payload["generated_at"]}`
- Output Root: `{payload["output_root"]}`

## Checks / 检查项

{checks_md}
"""


def build_p06_service(project_root: Path, store: ControlPlaneStore) -> ScaffoldBuilderService:
    return ScaffoldBuilderService(project_root=project_root, store=store)
