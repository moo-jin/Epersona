"""World sessions: each session is a persistent simulated world.

Consecutive events inside a session chain on top of the previous outcome
(git-like timesteps); any earlier timestep can be branched from.

Layout on disk:
  outputs/sessions/<session_id>/session.json   — metadata + timestep index
  outputs/sessions/<session_id>/t<N>.json      — full result payload of timestep N
"""
from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.utils.file_utils import OUTPUT_DIR

SESSIONS_DIR = OUTPUT_DIR / "sessions"


def _session_dir(session_id: str) -> Path:
    return SESSIONS_DIR / session_id


def _meta_path(session_id: str) -> Path:
    return _session_dir(session_id) / "session.json"


def _load_meta(session_id: str) -> dict[str, Any] | None:
    path = _meta_path(session_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _save_meta(meta: dict[str, Any]) -> None:
    directory = _session_dir(meta["id"])
    directory.mkdir(parents=True, exist_ok=True)
    _meta_path(meta["id"]).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def create_session(name: str) -> dict[str, Any]:
    meta = {
        "id": uuid.uuid4().hex[:12],
        "name": (name or "").strip() or f"World {datetime.now().strftime('%m-%d %H:%M')}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "timesteps": [],
    }
    _save_meta(meta)
    return meta


def list_sessions() -> list[dict[str, Any]]:
    if not SESSIONS_DIR.exists():
        return []
    sessions = []
    for directory in SESSIONS_DIR.iterdir():
        meta = _load_meta(directory.name) if directory.is_dir() else None
        if meta:
            sessions.append(meta)
    sessions.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    return sessions


def delete_session(session_id: str) -> bool:
    """Remove a world and every timestep in it. Returns False if it never existed."""
    directory = _session_dir(session_id)
    # Guard against a crafted id escaping the sessions directory.
    if not str(directory.resolve()).startswith(str(SESSIONS_DIR.resolve())):
        raise ValueError("Invalid session id.")
    if not directory.is_dir():
        return False
    shutil.rmtree(directory)
    return True


def add_timestep(
    session_id: str,
    event: str,
    summary: str,
    world_state: str,
    result_payload: dict[str, Any],
    parent_index: int | None,
) -> dict[str, Any] | None:
    meta = _load_meta(session_id)
    if meta is None:
        return None
    index = len(meta["timesteps"])
    entry = {
        "index": index,
        "event": event,
        "summary": summary[:400],
        "world_state": world_state,
        "parent_index": parent_index,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    payload_path = _session_dir(session_id) / f"t{index}.json"
    payload_path.write_text(json.dumps(result_payload, ensure_ascii=False), encoding="utf-8")
    meta["timesteps"].append(entry)
    _save_meta(meta)
    return entry


def get_timestep_payload(session_id: str, index: int) -> dict[str, Any] | None:
    path = _session_dir(session_id) / f"t{index}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def get_world_state(session_id: str, index: int) -> str:
    meta = _load_meta(session_id)
    if meta is None:
        return ""
    for entry in meta["timesteps"]:
        if entry["index"] == index:
            return str(entry.get("world_state", ""))
    return ""


def build_world_state(prior_state: str, event: str, result_payload: dict[str, Any]) -> str:
    """Compact cumulative world description passed into the next timestep's run."""
    rounds = result_payload.get("round_simulation") or {}
    comparison = result_payload.get("comparison") or {}
    lines: list[str] = []
    if prior_state:
        lines.append(prior_state)
    lines.append(f"[사건] {event}")
    headline = rounds.get("headline") or comparison.get("event_summary") or ""
    if headline:
        lines.append(f"[결과] {headline}")
    final_state = rounds.get("final_market_state", "")
    if final_state:
        lines.append(f"[시장 상태] {final_state}")
    outlooks = rounds.get("actor_outlooks") or []
    if outlooks:
        arrow = {"strong_up": "++", "up": "+", "neutral": "0", "down": "-", "strong_down": "--"}
        lines.append(
            "[포지션] " + ", ".join(f"{o.get('actor')}({arrow.get(o.get('direction'), '?')})" for o in outlooks[:8])
        )
    state = "\n".join(lines)
    # Keep the rolling state bounded: drop oldest lines beyond ~1800 chars.
    while len(state) > 1800 and "\n" in state:
        state = state.split("\n", 1)[1]
    return state
