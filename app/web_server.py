from __future__ import annotations

import json
import os
import queue
import socket
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from app.core.controller import AppController
from app.utils.api_credentials import api_key_configuration_error
from app.utils.errors import MissingApiKeyError, SimulationCancelledError
from app.utils.file_utils import (
    OUTPUT_DIR,
    append_event_registry,
    cache_entry_detail,
    delete_cache_entry,
    list_cache_entries,
    model_to_dict,
    read_json,
    restore_cache_entry,
    utc_now_iso,
    write_json,
)
from app.utils.history import append_run_history, clear_run_history, list_run_history
from app.utils.world_sessions import (
    add_timestep,
    build_world_state,
    create_session,
    delete_session,
    get_timestep_payload,
    get_world_state,
    list_sessions,
)
from app.utils.runtime_diagnostics import collect_runtime_diagnostics


def resolve_host_port(env: dict[str, str]) -> tuple[str, int]:
    """PaaS hosts (Railway, Heroku, ...) inject PORT and require binding
    0.0.0.0 — a hardcoded 127.0.0.1 would make the deploy "succeed" while
    the service stays unreachable. PORT's presence is the universal signal
    we're not on a laptop; local dev (no PORT set) keeps 127.0.0.1:8765.
    """
    port = int(env.get("PORT", "8765"))
    host = env.get("EPERSONA_WEB_HOST") or ("0.0.0.0" if "PORT" in env else "127.0.0.1")
    return host, port


HOST, PORT = resolve_host_port(os.environ)
WEB_ROOT = Path(__file__).resolve().parent / "web"
LAST_RESULT_PATH = OUTPUT_DIR / "last_result.json"


def save_last_result(payload: dict[str, Any]) -> None:
    """Persist the most recent run so a page refresh can restore the view."""
    try:
        write_json(LAST_RESULT_PATH, {"saved_at": utc_now_iso(), "payload": payload})
    except OSError:
        pass


def load_last_result() -> dict[str, Any] | None:
    if LAST_RESULT_PATH.exists():
        try:
            return read_json(LAST_RESULT_PATH)
        except (OSError, ValueError):
            pass
    # Fallback: runs made before this feature live on as world-session timesteps.
    newest_path: Path | None = None
    sessions_dir = OUTPUT_DIR / "sessions"
    if sessions_dir.exists():
        candidates = sorted(sessions_dir.glob("*/t*.json"), key=lambda p: p.stat().st_mtime)
        newest_path = candidates[-1] if candidates else None
    if newest_path is None:
        return None
    try:
        return {
            "saved_at": utc_now_iso(),
            "restored_from": "world_session",
            "payload": read_json(newest_path),
        }
    except (OSError, ValueError):
        return None


def answer_about_last_result(request: dict[str, Any]) -> dict[str, Any]:
    """Answer a question about the run currently on screen.

    The browser sends only the question, what it is looking at, and the recent
    turns — the result itself is already on disk, so nothing large crosses the wire.
    """
    from app.core.result_digest import build_result_digest, describe_focus

    question = str(request.get("question", "")).strip()
    if not question:
        raise ValueError("Enter a question.")

    result = None
    session_id = str(request.get("session_id") or "").strip()
    timestep = request.get("timestep")
    if session_id and timestep is not None:
        result = get_timestep_payload(session_id, int(timestep))
    if result is None:
        stored = load_last_result()
        result = (stored or {}).get("payload")
    if not result:
        raise ValueError("No simulation to ask about yet. Run one first.")

    digest = build_result_digest(result)
    if not digest:
        raise ValueError("This result has no simulation content to answer from.")

    controller = AppController()
    answer = controller.openai_client.answer_question(
        question=question,
        digest=digest,
        history=[
            item for item in (request.get("history") or []) if isinstance(item, dict)
        ],
        focus_note=describe_focus(request.get("focus")),
        language=str(request.get("language", "default")),
    )
    return {**model_to_dict(answer), "digest_chars": len(digest)}


def run_password_error(payload: dict[str, Any]) -> str | None:
    """Gate real (billed) simulation runs behind a shared password.

    Demo replays and every read-only endpoint stay open — only the two
    endpoints that trigger live OpenAI calls check this. Unset/blank
    EPERSONA_RUN_PASSWORD disables the gate entirely (local dev default).
    Returns an error message to send as 401, or None if the run may proceed.
    """
    required = os.environ.get("EPERSONA_RUN_PASSWORD", "").strip()
    if not required:
        return None
    if str(payload.get("access_password", "")).strip() != required:
        return "Incorrect access password."
    return None


def restore_runtime_backup(payload: dict[str, Any]) -> dict[str, int]:
    """Merge a trusted export into a mounted persistent data root.

    Existing cache files are never replaced with different data. Identical
    entries and history rows are skipped, making an interrupted upload safe
    to retry. The HTTP route is additionally password-gated and unavailable
    unless EPERSONA_DATA_ROOT explicitly points at persistent storage.
    """
    if not os.environ.get("EPERSONA_DATA_ROOT", "").strip():
        raise RuntimeError("Persistent data root is not configured.")

    cache_items = payload.get("cache_entries")
    history_items = payload.get("history_entries", [])
    last_result = payload.get("last_result")
    if not isinstance(cache_items, list) or not cache_items:
        raise ValueError("Backup must contain cache_entries.")
    if len(cache_items) > 500:
        raise ValueError("Backup contains too many cache entries.")
    if not isinstance(history_items, list) or len(history_items) > 500:
        raise ValueError("Invalid history_entries.")
    if last_result is not None and (
        not isinstance(last_result, dict) or not isinstance(last_result.get("payload"), dict)
    ):
        raise ValueError("Invalid last_result.")

    # Validate the outer shape before beginning any writes. The path and
    # cache wrapper are validated again by restore_cache_entry().
    normalized_cache: list[tuple[str, str, dict[str, Any]]] = []
    for item in cache_items:
        if not isinstance(item, dict) or not isinstance(item.get("data"), dict):
            raise ValueError("Invalid cache entry in backup.")
        normalized_cache.append(
            (str(item.get("cache_type", "")), str(item.get("filename", "")), item["data"])
        )
    if any(not isinstance(item, dict) for item in history_items):
        raise ValueError("Invalid history entry in backup.")

    cache_created = 0
    for cache_type, filename, data in normalized_cache:
        if restore_cache_entry(cache_type, filename, data):
            cache_created += 1

    existing_history = list_run_history(limit=500)
    history_created = 0
    for item in reversed(history_items):
        if item in existing_history:
            continue
        append_run_history(item)
        existing_history.append(item)
        event = str(item.get("event", "")).strip()
        if event:
            append_event_registry(event)
        history_created += 1

    last_result_created = 0
    if last_result is not None:
        existing_last_result = load_last_result()
        if existing_last_result is None:
            write_json(LAST_RESULT_PATH, last_result)
            last_result_created = 1
        elif existing_last_result != last_result:
            raise FileExistsError("Refusing to replace a different last result.")

    return {
        "cache_created": cache_created,
        "cache_total": len(list_cache_entries()),
        "history_created": history_created,
        "history_total": len(list_run_history(limit=500)),
        "last_result_created": last_result_created,
    }


def _is_authentication_error(message: str) -> bool:
    text = str(message or "").casefold()
    return any(
        marker in text
        for marker in (
            "invalid_api_key",
            "incorrect api key",
            "authenticationerror",
            "error code: 401",
            "status code: 401",
        )
    )


def public_run_error(exc: Exception) -> str:
    """Map internal/provider failures to a short message safe for browsers."""
    text = str(exc or "")
    folded = text.casefold()
    if isinstance(exc, MissingApiKeyError) or _is_authentication_error(text):
        return (
            "AI API 키 설정을 확인해 주세요. 운영자는 Railway Variables의 "
            "OPENAI_API_KEY를 올바른 실제 키로 설정해야 합니다."
        )
    if "insufficient_quota" in folded or "out of credits" in folded or "credit" in folded:
        return "AI API 계정의 크레딧이 부족합니다. 운영자가 결제 또는 사용량 설정을 확인해야 합니다."
    if "timed out" in folded or "timeout" in folded:
        return "AI 응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."
    return "시뮬레이션을 완료하지 못했습니다. 잠시 후 다시 시도하거나 운영자에게 문의해 주세요."


def safe_monitor_message(value: Any) -> str:
    text = str(value or "")
    if _is_authentication_error(text):
        return "\n[API] AI API 키 인증에 실패했습니다. 운영자 설정을 확인해 주세요.\n"
    return text


def redacted_run_options(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: "[redacted]" if key in {"access_password"} else value
        for key, value in payload.items()
    }


def payload_company_names(payload: dict[str, Any]) -> list[str]:
    raw_names = payload.get("company_names")
    if isinstance(raw_names, list):
        names = [str(item).strip() for item in raw_names if str(item).strip()]
        if names:
            return names
    company_name = str(payload.get("company_name", "")).strip()
    return [company_name] if company_name else []


class RunState:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.id = uuid.uuid4().hex
        self.payload = payload
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name=f"web-run-{self.id}", daemon=True)

    def start(self) -> None:
        self.emit("monitor", "[thread] Python background thread launching.\n")
        self.thread.start()
        self.emit("monitor", f"[thread] Background thread alive={self.thread.is_alive()}.\n")

    def emit(self, event: str, data: Any) -> None:
        if event == "monitor":
            data = safe_monitor_message(data)
        self.events.put((event, data))

    def stop(self) -> None:
        self.cancel_event.set()
        self.emit("monitor", "\n[cancel] Stop requested by user.\n")
        self.emit("status", "Stop requested: waiting for current step...")

    def _run(self) -> None:
        try:
            self.emit("status", "Worker started: preparing controller...")
            self.emit("monitor", "[worker] Worker thread started.\n")
            self.emit(
                "monitor",
                f"[worker] Options: {json.dumps(redacted_run_options(self.payload), ensure_ascii=False)}\n",
            )

            controller = AppController(
                default_model=self.payload.get("default_model"),
                high_quality_model=self.payload.get("high_quality_model"),
                web_search_tool=self.payload.get("web_search_tool", "web_search_preview"),
                timeout_seconds=float(self.payload.get("timeout_seconds", 120)),
            )
            self.emit("monitor", "[worker] Controller ready.\n")

            # World-session chaining: when continuing from a timestep, prepend the
            # accumulated world state so the new event unfolds on top of it.
            raw_event = self.payload["event"]
            session_id = str(self.payload.get("session_id") or "").strip()
            parent_index = self.payload.get("parent_timestep")
            effective_event = raw_event
            if session_id and parent_index is not None:
                prior_state = get_world_state(session_id, int(parent_index))
                if prior_state:
                    effective_event = (
                        "[이어지는 세계 — 지금까지의 전개]\n" + prior_state + "\n\n[새 이벤트]\n" + raw_event
                    )
                    self.emit("monitor", f"[world] Continuing from timestep t{parent_index} of session {session_id}.\n")
                    self.emit("status", f"세션 이어가기: t{parent_index} 이후의 세계에서 새 이벤트를 전개합니다.")
            self.payload = {**self.payload, "event": effective_event}

            company_names = payload_company_names(self.payload)
            if bool(self.payload.get("auto_select")) or not company_names:
                self.emit("status", "Auto-selecting the companies most central to this event...")
                company_names = controller.discover_companies(
                    event=self.payload["event"],
                    language=self.payload.get("language", "default"),
                    bypass_cache=bool(self.payload.get("bypass_cache", False)),
                    monitor_callback=lambda message: self.emit("monitor", message),
                    cancel_event=self.cancel_event,
                )
                self.emit("status", f"Auto-selected companies: {', '.join(company_names)}")
                self.emit("monitor", f"[discovery] Running with: {', '.join(company_names)}\n")
            if len(company_names) > 1:
                result = controller.run_multi_company_comparison(
                    company_names=company_names,
                    event=self.payload["event"],
                    mode=self.payload.get("mode", "fast"),
                    language=self.payload.get("language", "default"),
                    bypass_cache=bool(self.payload.get("bypass_cache", False)),
                    round_count=int(self.payload.get("round_count") or 0) or None,
                    competitor_link_max=(
                        int(self.payload["competitor_link_max"])
                        if self.payload.get("competitor_link_max") is not None
                        else None
                    ),
                    ecosystem_cluster_max=(
                        int(self.payload["ecosystem_cluster_max"])
                        if self.payload.get("ecosystem_cluster_max") is not None
                        else None
                    ),
                    status_callback=lambda message: self.emit("status", message),
                    monitor_callback=lambda message: self.emit("monitor", message),
                    stream_api_output=bool(self.payload.get("stream_api_output", True)),
                    cancel_event=self.cancel_event,
                )
                if self.cancel_event.is_set():
                    raise SimulationCancelledError("Simulation stopped by user.")

                result_payload = {
                        "result_type": "multi_company_comparison",
                        "comparison": model_to_dict(result.comparison),
                        "comparison_markdown": result.comparison_markdown,
                        "interaction_graph": model_to_dict(result.interaction_graph) if result.interaction_graph else None,
                        "interaction_graph_markdown": result.interaction_graph_markdown,
                        "round_simulation": model_to_dict(result.round_simulation) if result.round_simulation else None,
                        "round_simulation_markdown": result.round_simulation_markdown,
                        "scenario_branches": model_to_dict(result.scenario_branches) if result.scenario_branches else None,
                        "scenario_branches_markdown": result.scenario_branches_markdown,
                        "evidence_quality": model_to_dict(result.evidence_quality),
                        "company_results": [
                            {
                                "context_bundle": model_to_dict(company_result.context_bundle),
                                "prompt_bundle": model_to_dict(company_result.prompt_bundle),
                                "simulation": model_to_dict(company_result.simulation),
                                "markdown_report": company_result.markdown_report,
                                "evidence_quality": model_to_dict(company_result.evidence_quality),
                                "cache_hit": company_result.cache_hit,
                            }
                            for company_result in result.company_results
                        ],
                        "cache_hit": result.cache_hit,
                        "used_web_search": controller.uses_web_search,
                }
                if session_id:
                    prior_state = (
                        get_world_state(session_id, int(parent_index)) if parent_index is not None else ""
                    )
                    world_state = build_world_state(prior_state, raw_event, result_payload)
                    timestep = add_timestep(
                        session_id=session_id,
                        event=raw_event,
                        summary=result.comparison.event_summary,
                        world_state=world_state,
                        result_payload=result_payload,
                        parent_index=int(parent_index) if parent_index is not None else None,
                    )
                    if timestep:
                        result_payload["session"] = {"id": session_id, "timestep": timestep["index"]}
                        self.emit("monitor", f"[world] Saved as timestep t{timestep['index']}.\n")
                self.emit("result", result_payload)
                save_last_result(result_payload)
                append_run_history(
                    {
                        "result_type": "multi_company_comparison",
                        "companies": [item.simulation.company for item in result.company_results],
                        "event": raw_event,
                        "summary": result.comparison.event_summary,
                        "quality_score": result.evidence_quality.quality_score,
                        "cache_hit": result.cache_hit,
                    }
                )
                self.emit("done", "Complete")
                return

            result = controller.run_simulation(
                company_name=company_names[0],
                event=self.payload["event"],
                mode=self.payload.get("mode", "fast"),
                language=self.payload.get("language", "default"),
                bypass_cache=bool(self.payload.get("bypass_cache", False)),
                status_callback=lambda message: self.emit("status", message),
                monitor_callback=lambda message: self.emit("monitor", message),
                stream_api_output=bool(self.payload.get("stream_api_output", True)),
                cancel_event=self.cancel_event,
            )
            if self.cancel_event.is_set():
                raise SimulationCancelledError("Simulation stopped by user.")

            single_payload = {
                    "result_type": "single_company",
                    "context_bundle": model_to_dict(result.context_bundle),
                    "prompt_bundle": model_to_dict(result.prompt_bundle),
                    "simulation": model_to_dict(result.simulation),
                    "markdown_report": result.markdown_report,
                    "evidence_quality": model_to_dict(result.evidence_quality),
                    "cache_hit": result.cache_hit,
                    "used_web_search": controller.uses_web_search,
            }
            self.emit("result", single_payload)
            save_last_result(single_payload)
            append_run_history(
                {
                    "result_type": "single_company",
                    "companies": [result.simulation.company],
                    "event": raw_event,
                    "summary": result.simulation.event_summary,
                    "quality_score": result.evidence_quality.quality_score,
                    "cache_hit": result.cache_hit,
                }
            )
            self.emit("done", "Complete")
        except SimulationCancelledError as exc:
            self.emit("monitor", f"\n[monitor] Run stopped: {exc}\n")
            self.emit("done", "Stopped")
        except Exception as exc:
            message = public_run_error(exc)
            self.emit("monitor", f"\n[monitor] 실행 실패: {message}\n")
            self.emit("done", f"실행 실패: {message}")


runs: dict[str, RunState] = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "CorporatePersonaSimulatorWeb/0.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path in {"/", "/index.html"}:
            self._send_file(WEB_ROOT / "index.html", "text/html; charset=utf-8")
            return

        if self.path == "/api/cache":
            self._json({"entries": list_cache_entries()})
            return

        if self.path == "/api/last-result":
            data = load_last_result()
            if data is None:
                self.send_error(HTTPStatus.NOT_FOUND, "no previous result")
            else:
                self._json(data)
            return

        if self.path == "/api/demos":
            from app.core.demo_scenarios import list_demo_scenarios

            self._json({"demos": list_demo_scenarios()})
            return

        if self.path.startswith("/api/demos/"):
            from app.core.demo_scenarios import load_demo_scenario

            demo_id = unquote(self.path.rsplit("/", 1)[-1])
            payload = load_demo_scenario(demo_id)
            if payload is None:
                self.send_error(HTTPStatus.NOT_FOUND, "demo not found")
            else:
                self._json(payload)
            return

        if self.path == "/api/history":
            self._json({"entries": list_run_history()})
            return

        if self.path == "/api/sessions":
            self._json({"sessions": list_sessions()})
            return

        if self.path.startswith("/api/sessions/"):
            parts = self.path.strip("/").split("/")
            # api/sessions/<id>/timestep/<n>
            if len(parts) == 5 and parts[3] == "timestep":
                payload = get_timestep_payload(parts[2], int(parts[4]))
                if payload is None:
                    self.send_error(HTTPStatus.NOT_FOUND)
                else:
                    self._json(payload)
                return
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        if self.path == "/api/diagnostics":
            self._json(collect_runtime_diagnostics())
            return

        if self.path.startswith("/api/cache/"):
            self._cache_detail()
            return

        if self.path.startswith("/api/events/"):
            run_id = self.path.rsplit("/", 1)[-1]
            self._events(run_id)
            return

        if not self.path.startswith("/api/"):
            self._static_file()
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        if self.path.startswith("/api/sessions/"):
            session_id = unquote(self.path[len("/api/sessions/"):]).strip("/")
            try:
                if delete_session(session_id):
                    self._json({"deleted": session_id})
                else:
                    self.send_error(HTTPStatus.NOT_FOUND, "no such world")
            except ValueError as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            except OSError as exc:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path == "/api/admin/restore-runtime":
            try:
                if not os.environ.get("EPERSONA_RUN_PASSWORD", "").strip():
                    self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Restore requires a configured access password.")
                    return
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 5 * 1024 * 1024:
                    self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Invalid restore payload size.")
                    return
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                password_error = run_password_error(payload)
                if password_error:
                    self.send_error(HTTPStatus.UNAUTHORIZED, password_error)
                    return
                self._json(restore_runtime_backup(payload))
            except (FileExistsError, RuntimeError) as exc:
                self.send_error(HTTPStatus.CONFLICT, str(exc))
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            except OSError as exc:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if self.path == "/api/sessions":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                self._json(create_session(str(payload.get("name", ""))))
            except Exception as exc:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if self.path == "/api/chat":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                password_error = run_password_error(payload)
                if password_error:
                    self.send_error(HTTPStatus.UNAUTHORIZED, password_error)
                    return
                configuration_error = api_key_configuration_error()
                if configuration_error:
                    self._json({"error": configuration_error}, status=HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                self._json(answer_about_last_result(payload))
            except ValueError as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            except Exception as exc:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))
            return

        if self.path == "/api/estimate":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                from app.core.cache_probe import estimate_cache_plan

                self._json(
                    estimate_cache_plan(
                        company_names=[str(name) for name in payload.get("company_names", [])],
                        event=str(payload.get("event", "")),
                        mode=str(payload.get("mode", "fast")),
                        language=str(payload.get("language", "default")),
                        auto_select=bool(payload.get("auto_select", False)),
                        round_count=int(payload.get("round_count") or 0) or None,
                        competitor_max=(
                            int(payload["competitor_link_max"])
                            if payload.get("competitor_link_max") is not None
                            else None
                        ),
                        ecosystem_max=(
                            int(payload["ecosystem_cluster_max"])
                            if payload.get("ecosystem_cluster_max") is not None
                            else None
                        ),
                    )
                )
            except Exception as exc:
                self.send_error(HTTPStatus.BAD_REQUEST, str(exc))
            return

        if self.path == "/api/run-stream":
            self._run_stream()
            return

        if self.path == "/api/run":
            self._run_start()
            return

        if self.path.startswith("/api/stop/"):
            run_id = self.path.rsplit("/", 1)[-1]
            state = runs.get(run_id)
            if state:
                state.stop()
            self._json({"ok": True})
            return

        if self.path.startswith("/api/cache/delete/"):
            self._cache_delete()
            return

        if self.path == "/api/history/clear":
            clear_run_history()
            self._json({"ok": True})
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def _cache_path_parts(self, prefix: str) -> tuple[str, str]:
        rest = self.path.removeprefix(prefix).strip("/")
        parts = rest.split("/", 1)
        if len(parts) != 2:
            raise ValueError("Expected cache type and filename.")
        return unquote(parts[0]), unquote(parts[1])

    def _cache_detail(self) -> None:
        try:
            cache_type, filename = self._cache_path_parts("/api/cache/")
            self._json(cache_entry_detail(cache_type, filename))
        except FileNotFoundError:
            self.send_error(HTTPStatus.NOT_FOUND, "Cache file not found")
        except Exception as exc:
            self.send_error(HTTPStatus.BAD_REQUEST, str(exc))

    def _cache_delete(self) -> None:
        try:
            cache_type, filename = self._cache_path_parts("/api/cache/delete/")
            delete_cache_entry(cache_type, filename)
            self._json({"ok": True})
        except FileNotFoundError:
            self.send_error(HTTPStatus.NOT_FOUND, "Cache file not found")
        except Exception as exc:
            self.send_error(HTTPStatus.BAD_REQUEST, str(exc))

    def _run_start(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            password_error = run_password_error(payload)
            if password_error:
                self.send_error(HTTPStatus.UNAUTHORIZED, password_error)
                return

            company_names = payload_company_names(payload)
            auto_select = bool(payload.get("auto_select"))
            if (not any(company_names) and not auto_select) or not payload.get("event"):
                self.send_error(HTTPStatus.BAD_REQUEST, "company_names (or auto_select) and event are required")
                return
            configuration_error = api_key_configuration_error()
            if configuration_error:
                self._json({"error": configuration_error}, status=HTTPStatus.SERVICE_UNAVAILABLE)
                return

            state = RunState(payload)
            runs[state.id] = state
            state.start()
            self._json({"run_id": state.id})
        except Exception as exc:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

    def _events(self, run_id: str) -> None:
        state = runs.get(run_id)
        if not state:
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        self._send_sse_headers()
        self._stream_state_events(state, cleanup=True)

    def _run_stream(self) -> None:
        headers_sent = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            password_error = run_password_error(payload)
            if password_error:
                self.send_error(HTTPStatus.UNAUTHORIZED, password_error)
                return

            company_names = payload_company_names(payload)
            auto_select = bool(payload.get("auto_select"))
            if (not any(company_names) and not auto_select) or not payload.get("event"):
                self.send_error(HTTPStatus.BAD_REQUEST, "company_names (or auto_select) and event are required")
                return
            configuration_error = api_key_configuration_error()
            if configuration_error:
                self._json({"error": configuration_error}, status=HTTPStatus.SERVICE_UNAVAILABLE)
                return

            state = RunState(payload)
            runs[state.id] = state
            self._send_sse_headers()
            headers_sent = True
            if not self._write_sse("run_id", state.id):
                runs.pop(state.id, None)
                return

            state.start()
            self._stream_state_events(state, cleanup=True)
        except Exception as exc:
            if not headers_sent:
                self._json(
                    {"error": public_run_error(exc)},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
                return
            try:
                message = public_run_error(exc)
                self._write_sse("monitor", f"\n[monitor] 실행 실패: {message}\n")
                self._write_sse("done", f"실행 실패: {message}")
            except Exception:
                pass

    def _send_sse_headers(self) -> None:
        self.send_response(HTTPStatus.OK)
        self._send_cors_headers()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

    def _stream_state_events(self, state: RunState, cleanup: bool) -> None:
        try:
            while True:
                try:
                    event, data = state.events.get(timeout=20)
                except queue.Empty:
                    if not self._write_sse("monitor", "[heartbeat]\n"):
                        break
                    continue

                if not self._write_sse(event, data):
                    break
                if event == "done":
                    time.sleep(0.1)
                    if cleanup:
                        runs.pop(state.id, None)
                    break
        finally:
            self.close_connection = True

    def _write_sse(self, event: str, data: Any) -> bool:
        payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        try:
            self.wfile.write(payload.encode("utf-8"))
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, OSError):
            return False

    def _send_file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type)
        # Without this the browser keeps serving a stale canvas/JS after edits.
        self.send_header("Cache-Control", "no-cache, must-revalidate")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static_file(self) -> None:
        relative = unquote(urlparse(self.path).path).lstrip("/")
        path = (WEB_ROOT / relative).resolve()
        if WEB_ROOT.resolve() not in path.parents:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_types = {
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".html": "text/html; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
        }
        self._send_file(path, content_types.get(path.suffix.lower(), "application/octet-stream"))

    def _json(self, data: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")

    def end_headers(self) -> None:
        # The exhibition site embeds this app in an iframe from its own
        # origin — explicit allow, not just the absence of a blocking
        # header, so a host's default proxy/CDN headers can't override it.
        self.send_header("Content-Security-Policy", "frame-ancestors *")
        super().end_headers()


class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Refuse to share the port.

    Windows treats SO_REUSEADDR as "bind even if another process already listens
    here", so a second server instance silently coexists and browser requests get
    routed between the two — which surfaces as random 'Failed to fetch' errors.
    """

    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> None:
    try:
        server = ExclusiveThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        try:
            print(
                f"포트 {PORT}가 이미 사용 중입니다. 다른 서버 인스턴스가 실행 중입니다.\n"
                f"기존 창의 서버를 그대로 쓰거나, 종료한 뒤 다시 실행하세요."
            )
        except (OSError, UnicodeEncodeError):
            print(f"Port {PORT} is already in use by another server instance.")
        raise SystemExit(1) from None
    try:
        print(f"Corporate Persona Simulator web UI: http://{HOST}:{PORT}")
    except (AttributeError, OSError):
        pass
    server.serve_forever()


if __name__ == "__main__":
    main()
