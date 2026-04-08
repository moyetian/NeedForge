from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from urllib import error, request

from ..localization import localized_text
from ..p06.contracts import VALIDATION_REPORT_SCHEMA_NAME, VALIDATION_REPORT_SCHEMA_VERSION
from ..p06.service import build_p06_service
from ..store import ControlPlaneStore, utc_now
from ..template_gate import ensure_runtime_smoke_enabled
from ..template_registry import extract_template_id
from .contracts import RUNTIME_SMOKE_REPORT_SCHEMA_NAME, RUNTIME_SMOKE_REPORT_SCHEMA_VERSION


class RuntimeSmokeError(RuntimeError):
    pass


class RuntimeSmokeService:
    def __init__(self, project_root: Path, store: ControlPlaneStore) -> None:
        self.project_root = project_root
        self.store = store

    def scaffold_root(self, run_id: str) -> Path:
        return self.store.root / "data" / "runs" / run_id / "output" / "app"

    def scaffold_paths(self, run_id: str) -> tuple[Path, Path, Path]:
        scaffold_root = self.scaffold_root(run_id)
        frontend_root = scaffold_root / "frontend"
        backend_root = scaffold_root / "backend"
        return scaffold_root, frontend_root, backend_root / "app" / "main.py"

    def manifest_path(self, run_id: str) -> Path:
        return self.scaffold_root(run_id) / "app-manifest.json"

    def has_scaffold_output(self, run_id: str) -> bool:
        _scaffold_root, frontend_root, backend_main = self.scaffold_paths(run_id)
        manifest_path = self.manifest_path(run_id)
        run = self.store.get_run(run_id)
        template_id = extract_template_id(run.constraints if run is not None else {}) if run is not None else ""
        if not template_id and manifest_path.exists():
            template_id = str(self._load_manifest_payload(manifest_path).get("template_id", ""))
        if template_id == "nextjs-supabase":
            return frontend_root.exists() and manifest_path.exists()
        return frontend_root.exists() and backend_main.exists()

    def run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        template = ensure_runtime_smoke_enabled(run, phase_name="P07 runtime smoke")

        scaffold_root, frontend_root, backend_main = self.scaffold_paths(run_id)
        backend_root = backend_main.parent.parent
        manifest_path = self.manifest_path(run_id)
        if template.template_id == "nextjs-supabase":
            if not frontend_root.exists() or not manifest_path.exists():
                raise ValueError("P06 scaffold output is unavailable; generate scaffold before runtime smoke.")
        elif not frontend_root.exists() or not backend_main.exists():
            raise ValueError("P06 scaffold output is unavailable; generate scaffold before runtime smoke.")

        self.store.append_event(
            run_id,
            level="info",
            event_type="runtime-smoke-started",
            message="P07 runtime smoke started.",
            detail={"output_root": str(scaffold_root.relative_to(self.store.root))},
        )

        payload = self._initial_payload(run_id=run_id, scaffold_root=scaffold_root)
        overall_status = "passed"
        try:
            payload["frontend"]["install"] = self._run_command(
                ["npm", "install"],
                cwd=frontend_root,
                success_detail="frontend npm install passed",
                env=self._npm_env(),
            )
            payload["frontend"]["build"] = self._run_command(
                ["npm", "run", "build"],
                cwd=frontend_root,
                success_detail="frontend production build passed",
                env=self._npm_env(),
            )

            if template.template_id == "nextjs-supabase":
                preview_checks = self._run_nextjs_preview_smoke(run_id, scaffold_root, frontend_root)
                payload["backend"].update(preview_checks)
                payload["notes"].append(
                    "Preview runtime smoke ran against a temporary Next.js server on localhost and cleaned it up automatically."
                )
            else:
                generated_app = self._load_generated_app(run_id, backend_main)
                payload["backend"]["import"] = {
                    "status": "passed",
                    "detail": "generated backend imported successfully",
                }
                backend_checks = self._run_backend_smoke(run_id, backend_root)
                payload["backend"].update(backend_checks)
                payload["notes"].append(
                    "Backend API smoke ran against a temporary uvicorn process on localhost and cleaned it up automatically."
                )
        except Exception as exc:
            overall_status = "failed"
            payload["notes"].append(str(exc))
            payload["failure_reason"] = str(exc)

        payload["overall_status"] = overall_status
        validation_payload = self._update_validation_report(run_id, payload)
        self._save_runtime_smoke_artifacts(run_id, payload)
        self.store.append_event(
            run_id,
            level="info" if overall_status == "passed" else "error",
            event_type="runtime-smoke-completed" if overall_status == "passed" else "runtime-smoke-failed",
            message=f"P07 runtime smoke {overall_status}.",
            detail={"overall_status": overall_status, "artifact_name": "runtime-smoke-report"},
        )
        return {
            "run_id": run_id,
            "overall_status": overall_status,
            "runtime_smoke_report": payload,
            "validation_report": validation_payload,
        }

    def _initial_payload(self, run_id: str, scaffold_root: Path) -> dict[str, Any]:
        return {
            "schema": RUNTIME_SMOKE_REPORT_SCHEMA_NAME,
            "schema_version": RUNTIME_SMOKE_REPORT_SCHEMA_VERSION,
            "run_id": run_id,
            "generated_at": utc_now(),
            "output_root": str(scaffold_root.relative_to(self.store.root)),
            "overall_status": "pending",
            "frontend": {
                "install": {"status": "pending", "command": "npm install", "detail": "not started"},
                "build": {"status": "pending", "command": "npm run build", "detail": "not started"},
            },
            "backend": {
                "import": {"status": "pending", "detail": "not started"},
                "health": {"status": "pending"},
                "manifest": {"status": "pending"},
                "list_habits": {"status": "pending"},
                "write_smoke": {"status": "pending"},
            },
            "notes": [],
        }

    def _run_command(
        self,
        command: list[str],
        cwd: Path,
        success_detail: str,
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )
        except FileNotFoundError as exc:
            raise RuntimeSmokeError(f"command unavailable: {' '.join(command)} ({exc})") from exc
        except subprocess.CalledProcessError as exc:
            stdout = self._trim_output(exc.stdout)
            stderr = self._trim_output(exc.stderr)
            detail = stderr or stdout or f"command failed: {' '.join(command)}"
            raise RuntimeSmokeError(detail) from exc

        detail = self._trim_output(completed.stdout) or success_detail
        return {
            "status": "passed",
            "command": " ".join(command),
            "detail": detail,
        }

    def _npm_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["NEXT_TELEMETRY_DISABLED"] = "1"
        env.setdefault("NPM_CONFIG_CACHE", "/tmp/needforge-npm-cache")
        return env

    def _load_manifest_payload(self, manifest_path: Path) -> dict[str, Any]:
        if not manifest_path.exists():
            raise RuntimeSmokeError(f"generated manifest is unavailable: {manifest_path}")
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeSmokeError(f"generated manifest is invalid JSON: {manifest_path}") from exc
        if not isinstance(payload, dict):
            raise RuntimeSmokeError(f"generated manifest must be a JSON object: {manifest_path}")
        return payload

    def _load_generated_app(self, run_id: str, backend_main: Path) -> Any:
        module_name = f"generated_runtime_smoke_{run_id}"
        spec = importlib.util.spec_from_file_location(module_name, backend_main)
        if spec is None or spec.loader is None:
            raise RuntimeSmokeError(f"unable to load generated backend from {backend_main}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        generated_app = getattr(module, "app", None)
        if generated_app is None:
            raise RuntimeSmokeError(f"generated backend missing FastAPI app at {backend_main}")
        return generated_app

    def _run_nextjs_preview_smoke(self, run_id: str, scaffold_root: Path, frontend_root: Path) -> dict[str, Any]:
        manifest = self._load_manifest_payload(scaffold_root / "app-manifest.json")
        product_name = str(manifest.get("product_name", ""))
        product_name_localized = manifest.get("product_name_localized", {})
        expected_names = {
            value
            for value in (
                product_name,
                str(product_name_localized.get("en", "")) if isinstance(product_name_localized, dict) else "",
                str(product_name_localized.get("zh", "")) if isinstance(product_name_localized, dict) else "",
            )
            if value
        }
        expected_seed_name = self._expected_preview_seed_name(product_name)

        port = self._reserve_port()
        process = self._start_frontend_process(frontend_root, port)
        base_url = f"http://127.0.0.1:{port}"
        try:
            page = self._wait_for_frontend(process, f"{base_url}/")
            matched_name = next((name for name in expected_names if name in page), "")
            if not matched_name:
                raise RuntimeSmokeError("GET / did not render the preview product name from app-manifest.json")
            if expected_seed_name and expected_seed_name not in page:
                raise RuntimeSmokeError(f"GET / did not render the seeded preview item `{expected_seed_name}`")

            action_labels = [label for label in ("添加项目", "记录一次", "归档", "恢复") if label in page]
            if len(action_labels) < 2:
                raise RuntimeSmokeError("GET / did not expose the expected preview mutation controls")

            return {
                "import": {
                    "status": "passed",
                    "detail": "generated preview manifest loaded successfully",
                },
                "health": {
                    "status": "passed",
                    "response": {
                        "status": "ok",
                        "path": "/",
                        "matched_product_name": matched_name,
                    },
                },
                "manifest": {
                    "status": "passed",
                    "template_id": str(manifest.get("template_id", "")),
                    "product_name": product_name,
                    "selected_opportunity_id": str(manifest.get("selected_opportunity_id", "")),
                    "included_feature_ids": manifest.get("included_feature_ids", []),
                },
                "list_habits": {
                    "status": "passed",
                    "item_count": 1,
                    "detail": f"Preview page rendered seeded item `{expected_seed_name}`.",
                },
                "write_smoke": {
                    "status": "passed",
                    "detail": "Preview page exposed client-side mutation controls.",
                    "verified_controls": action_labels,
                    "page_excerpt": self._trim_output(page, max_chars=240),
                },
            }
        finally:
            self._stop_process(process)

    def _run_backend_smoke(self, run_id: str, backend_root: Path) -> dict[str, Any]:
        port = self._reserve_port()
        process = self._start_backend_process(backend_root, port)
        base_url = f"http://127.0.0.1:{port}"
        try:
            health_payload = self._wait_for_backend(process, f"{base_url}/health")
            if health_payload.get("status") != "ok":
                raise RuntimeSmokeError("GET /health did not return status=ok")

            manifest_payload = self._request_json(f"{base_url}/api/manifest")
            habits_payload = self._request_json(f"{base_url}/api/habits")
            initial_items = habits_payload.get("items", [])
            if not isinstance(initial_items, list):
                raise RuntimeSmokeError("GET /api/habits did not return an items list")

            habit_name = f"Runtime Smoke {run_id[-4:]} {uuid.uuid4().hex[:6]}"
            created_habit = self._request_json(
                f"{base_url}/api/habits",
                payload={"name": habit_name, "cadence": "daily"},
            )
            created_habit_id = str(created_habit.get("id", ""))
            if not created_habit_id:
                raise RuntimeSmokeError("POST /api/habits did not return an id")

            created_checkin = self._request_json(
                f"{base_url}/api/habits/{created_habit_id}/checkins",
                payload={"outcome": "completed"},
            )
            created_checkin_id = str(created_checkin.get("id", ""))
            if not created_checkin_id:
                raise RuntimeSmokeError("POST /api/habits/{id}/checkins did not return an id")

            final_payload = self._request_json(f"{base_url}/api/habits")
            final_items = final_payload.get("items", [])
            created_item = next((item for item in final_items if item.get("id") == created_habit_id), None)
            if created_item is None:
                raise RuntimeSmokeError("follow-up GET /api/habits did not include the created habit")
            if int(created_item.get("checkins", 0)) != 1 or created_item.get("latest_outcome") != "completed":
                raise RuntimeSmokeError("follow-up GET /api/habits did not reflect the completed check-in")
            return {
                "health": {"status": "passed", "response": health_payload},
                "manifest": {
                    "status": "passed",
                    "product_name": manifest_payload.get("product_name", ""),
                    "selected_opportunity_id": manifest_payload.get("selected_opportunity_id", ""),
                    "included_feature_ids": manifest_payload.get("included_feature_ids", []),
                },
                "list_habits": {
                    "status": "passed",
                    "item_count": len(initial_items),
                },
                "write_smoke": {
                    "status": "passed",
                    "created_habit_id": created_habit_id,
                    "created_checkin_id": created_checkin_id,
                    "post_checkin_state": {
                        "checkins": created_item.get("checkins"),
                        "latest_outcome": created_item.get("latest_outcome"),
                        "needs_recovery": created_item.get("needs_recovery"),
                    },
                },
            }
        finally:
            self._stop_process(process)

    def _start_backend_process(self, backend_root: Path, port: int) -> subprocess.Popen[str]:
        env = os.environ.copy()
        pythonpath_parts = [str(backend_root)]
        if env.get("PYTHONPATH"):
            pythonpath_parts.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=self.store.root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def _start_frontend_process(self, frontend_root: Path, port: int) -> subprocess.Popen[str]:
        env = self._npm_env()
        return subprocess.Popen(
            [
                "npm",
                "run",
                "start",
                "--",
                "--hostname",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=frontend_root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def _wait_for_backend(
        self,
        process: subprocess.Popen[str],
        health_url: str,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        deadline = time.time() + timeout_seconds
        last_error = ""
        while time.time() < deadline:
            if process.poll() is not None:
                output = self._trim_output(process.stdout.read() if process.stdout else "")
                raise RuntimeSmokeError(f"generated backend exited before health check passed: {output or process.returncode}")
            try:
                return self._request_json(health_url)
            except RuntimeSmokeError as exc:
                last_error = str(exc)
                time.sleep(0.2)
        raise RuntimeSmokeError(f"generated backend did not become healthy within {timeout_seconds:.0f}s: {last_error or 'timeout'}")

    def _wait_for_frontend(
        self,
        process: subprocess.Popen[str],
        page_url: str,
        timeout_seconds: float = 20.0,
    ) -> str:
        deadline = time.time() + timeout_seconds
        last_error = ""
        while time.time() < deadline:
            if process.poll() is not None:
                output = self._trim_output(process.stdout.read() if process.stdout else "")
                raise RuntimeSmokeError(
                    f"generated frontend exited before preview page became ready: {output or process.returncode}"
                )
            try:
                return self._request_text(page_url)
            except RuntimeSmokeError as exc:
                last_error = str(exc)
                time.sleep(0.3)
        raise RuntimeSmokeError(
            f"generated frontend did not become ready within {timeout_seconds:.0f}s: {last_error or 'timeout'}"
        )

    def _request_json(self, url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = None
        headers = {}
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = request.Request(url, data=body, headers=headers)
        try:
            with request.urlopen(req, timeout=5) as response:
                content = response.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeSmokeError(f"{req.get_method()} {url} returned {exc.code}: {detail}") from exc
        except Exception as exc:
            raise RuntimeSmokeError(f"{req.get_method()} {url} failed: {exc}") from exc
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeSmokeError(f"{req.get_method()} {url} returned invalid JSON: {content}") from exc
        if not isinstance(payload, dict):
            raise RuntimeSmokeError(f"{req.get_method()} {url} did not return a JSON object")
        return payload

    def _request_text(self, url: str) -> str:
        req = request.Request(url)
        try:
            with request.urlopen(req, timeout=5) as response:
                return response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeSmokeError(f"{req.get_method()} {url} returned {exc.code}: {detail}") from exc
        except Exception as exc:
            raise RuntimeSmokeError(f"{req.get_method()} {url} failed: {exc}") from exc

    def _stop_process(self, process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    def _reserve_port(self) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def _expected_preview_seed_name(self, product_name: str) -> str:
        lowered = product_name.lower()
        if "goal" in lowered:
            return "First Goal"
        if "routine" in lowered:
            return "Morning Routine"
        if "habit" in lowered:
            return "Morning Habit"
        return "First Item"

    def _update_validation_report(self, run_id: str, runtime_payload: dict[str, Any]) -> dict[str, Any]:
        validation_path = self.store.root / "data" / "runs" / run_id / "artifacts" / "P06" / "validation-report.json"
        if not validation_path.exists():
            raise RuntimeSmokeError("validation-report.json is unavailable for this run")

        payload = json.loads(validation_path.read_text(encoding="utf-8"))
        checks = payload.get("checks", [])
        normalized_checks = [self._normalize_validation_check(item) for item in checks if isinstance(item, dict)]
        smoke_detail_en = self._build_validation_detail(runtime_payload)
        smoke_detail_zh = self._build_validation_detail_zh(runtime_payload)
        updated = False
        for item in normalized_checks:
            if item["name"] == "manual-runtime-smoke":
                item["name_localized"] = localized_text("Runtime Smoke", "运行验证").to_dict()
                item["status"] = runtime_payload["overall_status"]
                item["detail"] = smoke_detail_en
                item["detail_localized"] = localized_text(smoke_detail_en, smoke_detail_zh).to_dict()
                updated = True
                break
        if not updated:
            normalized_checks.append(
                {
                    "name": "manual-runtime-smoke",
                    "name_localized": localized_text("Runtime Smoke", "运行验证").to_dict(),
                    "status": runtime_payload["overall_status"],
                    "detail": smoke_detail_en,
                    "detail_localized": localized_text(smoke_detail_en, smoke_detail_zh).to_dict(),
                }
            )

        payload["schema"] = VALIDATION_REPORT_SCHEMA_NAME
        payload["schema_version"] = VALIDATION_REPORT_SCHEMA_VERSION
        payload["generated_at"] = runtime_payload["generated_at"]
        payload["checks"] = normalized_checks

        p06 = build_p06_service(self.project_root, self.store)
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P06",
            artifact_name="validation-report",
            format_name="json",
            content=payload,
            schema_name=VALIDATION_REPORT_SCHEMA_NAME,
            schema_version=VALIDATION_REPORT_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P06",
            artifact_name="validation-report",
            format_name="md",
            content=p06._render_validation_markdown(payload),
            schema_name=VALIDATION_REPORT_SCHEMA_NAME,
            schema_version=VALIDATION_REPORT_SCHEMA_VERSION,
        )
        return payload

    def _normalize_validation_check(self, item: dict[str, Any]) -> dict[str, Any]:
        name = str(item.get("name", ""))
        detail = str(item.get("detail", ""))
        name_localized = item.get("name_localized")
        if not isinstance(name_localized, dict):
            name_localized = self._default_check_name_localized(name)
        detail_localized = item.get("detail_localized")
        if not isinstance(detail_localized, dict):
            detail_localized = localized_text(detail, detail).to_dict()
        return {
            "name": name,
            "name_localized": name_localized,
            "status": str(item.get("status", "pending")),
            "detail": detail,
            "detail_localized": detail_localized,
        }

    def _default_check_name_localized(self, name: str) -> dict[str, str]:
        mapping = {
            "required-files-present": localized_text("Required Files Present", "必要文件存在"),
            "backend-python-compile": localized_text("Backend Python Compile", "后端 Python 编译"),
            "feature-manifest-sync": localized_text("Feature Manifest Sync", "功能清单同步"),
            "manual-runtime-smoke": localized_text("Runtime Smoke", "运行验证"),
        }
        return mapping.get(name, localized_text(name, name)).to_dict()

    def _build_validation_detail(self, runtime_payload: dict[str, Any]) -> str:
        template_id = str(runtime_payload.get("backend", {}).get("manifest", {}).get("template_id", ""))
        if runtime_payload["overall_status"] == "passed":
            if template_id == "nextjs-supabase":
                return (
                    "Scripted preview runtime smoke passed: frontend npm install/build passed; temporary Next.js "
                    "server rendered the manifest-backed page, seeded preview item, and mutation controls."
                )
            return (
                "Scripted runtime smoke passed: frontend npm install/build passed; backend import, /health, "
                "/api/manifest, /api/habits and write flow all succeeded."
            )
        if template_id == "nextjs-supabase":
            return f"Scripted preview runtime smoke failed: {runtime_payload.get('failure_reason', 'unknown runtime smoke failure')}"
        return f"Scripted runtime smoke failed: {runtime_payload.get('failure_reason', 'unknown runtime smoke failure')}"

    def _build_validation_detail_zh(self, runtime_payload: dict[str, Any]) -> str:
        template_id = str(runtime_payload.get("backend", {}).get("manifest", {}).get("template_id", ""))
        if runtime_payload["overall_status"] == "passed":
            if template_id == "nextjs-supabase":
                return "脚本化预览运行验证已通过：前端 npm install/build 成功；临时 Next.js 服务已成功渲染 manifest 驱动的页面、seed 项和交互控件。"
            return "脚本化运行验证已通过：前端 npm install/build 成功；后端 import、/health、/api/manifest、/api/habits 和写路径验证均成功。"
        if template_id == "nextjs-supabase":
            return f"脚本化预览运行验证失败：{runtime_payload.get('failure_reason', '未知运行验证失败')}"
        return f"脚本化运行验证失败：{runtime_payload.get('failure_reason', '未知运行验证失败')}"

    def _save_runtime_smoke_artifacts(self, run_id: str, payload: dict[str, Any]) -> None:
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P07",
            artifact_name="runtime-smoke-report",
            format_name="json",
            content=payload,
            schema_name=RUNTIME_SMOKE_REPORT_SCHEMA_NAME,
            schema_version=RUNTIME_SMOKE_REPORT_SCHEMA_VERSION,
        )
        self.store.save_artifact(
            run_id=run_id,
            phase_name="P07",
            artifact_name="runtime-smoke-report",
            format_name="md",
            content=self._render_markdown(payload),
            schema_name=RUNTIME_SMOKE_REPORT_SCHEMA_NAME,
            schema_version=RUNTIME_SMOKE_REPORT_SCHEMA_VERSION,
        )

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        write_smoke = payload["backend"]["write_smoke"]
        list_habits = payload["backend"]["list_habits"]
        template_id = str(payload["backend"].get("manifest", {}).get("template_id", ""))
        if template_id == "nextjs-supabase":
            preview_detail = list_habits.get("detail", f"item_count={list_habits.get('item_count', 0)}")
            lines = [
                "# Runtime Smoke Report",
                "",
                f"- Run ID: `{payload['run_id']}`",
                f"- Generated At: `{payload['generated_at']}`",
                f"- Output Root: `{payload['output_root']}`",
                f"- Overall Status: `{payload['overall_status']}`",
                "",
                "## Frontend",
                "",
                f"- `npm install` `{payload['frontend']['install']['status']}` - {payload['frontend']['install']['detail']}",
                f"- `npm run build` `{payload['frontend']['build']['status']}` - {payload['frontend']['build']['detail']}",
                "",
                "## Preview Runtime",
                "",
                f"- manifest load `{payload['backend']['import']['status']}` - {payload['backend']['import']['detail']}",
                f"- `GET /` `{payload['backend']['health']['status']}` - {json.dumps(payload['backend']['health'].get('response', {}), ensure_ascii=False)}",
                (
                    f"- manifest `{payload['backend']['manifest']['status']}` - "
                    f"{payload['backend']['manifest'].get('product_name', '')}"
                ),
                f"- seeded preview `{list_habits['status']}` - {preview_detail}",
                f"- preview controls `{write_smoke['status']}` - {write_smoke.get('detail', '')}",
            ]
            if payload["notes"]:
                lines.extend(["", "## Notes", ""])
                lines.extend(f"- {note}" for note in payload["notes"])
            return "\n".join(lines).rstrip() + "\n"

        lines = [
            "# Runtime Smoke Report",
            "",
            f"- Run ID: `{payload['run_id']}`",
            f"- Generated At: `{payload['generated_at']}`",
            f"- Output Root: `{payload['output_root']}`",
            f"- Overall Status: `{payload['overall_status']}`",
            "",
            "## Frontend",
            "",
            f"- `npm install` `{payload['frontend']['install']['status']}` - {payload['frontend']['install']['detail']}",
            f"- `npm run build` `{payload['frontend']['build']['status']}` - {payload['frontend']['build']['detail']}",
            "",
            "## Backend",
            "",
            f"- import `{payload['backend']['import']['status']}` - {payload['backend']['import']['detail']}",
            f"- `GET /health` `{payload['backend']['health']['status']}` - {json.dumps(payload['backend']['health'].get('response', {}), ensure_ascii=False)}",
            (
                f"- `GET /api/manifest` `{payload['backend']['manifest']['status']}` - "
                f"{payload['backend']['manifest'].get('product_name', '')}"
            ),
            f"- `GET /api/habits` `{list_habits['status']}` - item_count={list_habits.get('item_count', 0)}",
            "",
            "## Write Flow",
            "",
            (
                f"- `POST /api/habits` / `POST /api/habits/{{id}}/checkins` `{write_smoke['status']}` - "
                f"created `{write_smoke.get('created_habit_id', '')}` and `{write_smoke.get('created_checkin_id', '')}`"
            ),
            (
                f"- Follow-up state: "
                f"{json.dumps(write_smoke.get('post_checkin_state', {}), ensure_ascii=False)}"
            ),
        ]
        if payload["notes"]:
            lines.extend(["", "## Notes", ""])
            lines.extend(f"- {note}" for note in payload["notes"])
        return "\n".join(lines).rstrip() + "\n"

    def _trim_output(self, value: str | None, max_chars: int = 600) -> str:
        if not value:
            return ""
        trimmed = value.strip()
        if len(trimmed) <= max_chars:
            return trimmed
        return trimmed[: max_chars - 3] + "..."
