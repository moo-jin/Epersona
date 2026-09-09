from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar
from uuid import uuid4

from pydantic import BaseModel

from app.utils.schema_normalizer import normalize_schema_keys


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _data_root() -> Path:
    """Where cache/ and outputs/ live — separate from PROJECT_ROOT so a
    deploy can point runtime data at a mounted persistent volume (e.g.
    Railway) without moving the code checkout itself. Code-relative paths
    (DEMO_DIR, WEB_ROOT, ...) keep using PROJECT_ROOT and are unaffected.
    Unset EPERSONA_DATA_ROOT reproduces today's behavior exactly.
    """
    override = os.environ.get("EPERSONA_DATA_ROOT", "").strip()
    return Path(override) if override else PROJECT_ROOT


PROJECT_ROOT = _project_root()
DATA_ROOT = _data_root()
CACHE_ROOT = DATA_ROOT / "cache"
PROMPT_CACHE_DIR = CACHE_ROOT / "prompt_bundles"
MACRO_CONTEXT_CACHE_DIR = CACHE_ROOT / "macro_contexts"
BEHAVIOR_FRAMEWORK_CACHE_DIR = CACHE_ROOT / "behavior_frameworks"
COMPANY_PROFILE_CACHE_DIR = CACHE_ROOT / "company_profiles"
EVENT_CONTEXT_CACHE_DIR = CACHE_ROOT / "event_contexts"
SIMULATION_CACHE_DIR = CACHE_ROOT / "simulations"
COMPARISON_CACHE_DIR = CACHE_ROOT / "comparisons"
INTERACTION_GRAPH_CACHE_DIR = CACHE_ROOT / "interaction_graphs"
ROUND_SIMULATION_CACHE_DIR = CACHE_ROOT / "round_simulations"
SCENARIO_BRANCH_CACHE_DIR = CACHE_ROOT / "scenario_branches"
CLASSIFICATION_CACHE_DIR = CACHE_ROOT / "classifications"
CONSENSUS_CACHE_DIR = CACHE_ROOT / "consensus_simulations"
EVENT_REGISTRY_PATH = CACHE_ROOT / "event_registry.json"
OUTPUT_DIR = DATA_ROOT / "outputs"

T = TypeVar("T", bound=BaseModel)


def ensure_app_dirs() -> None:
    for path in (
        PROMPT_CACHE_DIR,
        MACRO_CONTEXT_CACHE_DIR,
        BEHAVIOR_FRAMEWORK_CACHE_DIR,
        COMPANY_PROFILE_CACHE_DIR,
        EVENT_CONTEXT_CACHE_DIR,
        SIMULATION_CACHE_DIR,
        COMPARISON_CACHE_DIR,
        INTERACTION_GRAPH_CACHE_DIR,
        ROUND_SIMULATION_CACHE_DIR,
        SCENARIO_BRANCH_CACHE_DIR,
        CLASSIFICATION_CACHE_DIR,
        CONSENSUS_CACHE_DIR,
        OUTPUT_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


def load_event_registry() -> list[dict[str, Any]]:
    """Past simulated events, used for semantic cache reuse of equivalent prompts."""
    if EVENT_REGISTRY_PATH.exists():
        try:
            data = json.loads(EVENT_REGISTRY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [entry for entry in data if isinstance(entry, dict) and entry.get("event")]
        except (OSError, json.JSONDecodeError):
            return []
    return []


def append_event_registry(event: str) -> None:
    entries = load_event_registry()
    normalized = " ".join(event.casefold().split())
    if any(" ".join(str(entry["event"]).casefold().split()) == normalized for entry in entries):
        return
    entries.append({"event": event, "created_at": datetime.now(timezone.utc).isoformat()})
    EVENT_REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVENT_REGISTRY_PATH.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


def cache_key(*parts: str) -> str:
    normalized = "\n".join(part.strip().casefold() for part in parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def payload_hash(data: Any) -> str:
    normalized = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic replace: parallel actor pipelines write caches concurrently, and
    # a half-written JSON must never be observable at the final path.
    tmp = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            # Windows: the destination is briefly locked while another thread
            # reads it or lands its own replace. Readers close within ms.
            time.sleep(0.02 * (attempt + 1))
    # Still locked: a concurrent writer for the same key has landed an
    # equivalent fresh payload — yield to it rather than corrupt anything.
    try:
        tmp.unlink()
    except OSError:
        pass


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def parse_model(model_type: type[T], data: Any) -> T:
    return model_type.model_validate(normalize_schema_keys(data))


def write_cache(path: Path, payload: BaseModel | dict[str, Any]) -> None:
    data = model_to_dict(payload) if isinstance(payload, BaseModel) else payload
    write_json(
        path,
        {
            "created_at": utc_now_iso(),
            "payload": data,
        },
    )


def read_cache(path: Path, model_type: type[T], ttl_hours: int) -> T | None:
    if not path.exists():
        return None

    try:
        cached = read_json(path)
        created_at = datetime.fromisoformat(cached["created_at"])
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)

        expires_at = created_at + timedelta(hours=ttl_hours)
        if datetime.now(timezone.utc) > expires_at:
            return None

        return parse_model(model_type, cached["payload"])
    except Exception:
        # A corrupt or schema-incompatible entry (cache/ is shared across branches
        # whose models differ) is a cache MISS, never a crash: regenerate instead.
        return None


def _cache_sections() -> dict[str, tuple[Path, str, int]]:
    return {
        "macro_context": (MACRO_CONTEXT_CACHE_DIR, "MACRO_CONTEXT_TTL_HOURS", 24),
        "behavior_framework": (BEHAVIOR_FRAMEWORK_CACHE_DIR, "BEHAVIOR_FRAMEWORK_TTL_HOURS", 720),
        "company_profile": (COMPANY_PROFILE_CACHE_DIR, "COMPANY_PROFILE_TTL_HOURS", 168),
        "event_context": (EVENT_CONTEXT_CACHE_DIR, "EVENT_CONTEXT_TTL_HOURS", 24),
        "prompt_bundle": (PROMPT_CACHE_DIR, "CACHE_TTL_HOURS", 24),
        "final_simulation": (SIMULATION_CACHE_DIR, "CACHE_TTL_HOURS", 24),
        "multi_company_comparison": (COMPARISON_CACHE_DIR, "COMPARISON_TTL_HOURS", 24),
        "interaction_graph": (INTERACTION_GRAPH_CACHE_DIR, "INTERACTION_GRAPH_TTL_HOURS", 24),
        "round_simulation": (ROUND_SIMULATION_CACHE_DIR, "ROUND_SIMULATION_TTL_HOURS", 24),
        "scenario_branches": (SCENARIO_BRANCH_CACHE_DIR, "SCENARIO_BRANCH_TTL_HOURS", 24),
        "classification": (CLASSIFICATION_CACHE_DIR, "CACHE_TTL_HOURS", 24),
        "consensus_simulation": (CONSENSUS_CACHE_DIR, "CACHE_TTL_HOURS", 24),
    }


def cache_ttl_hours(cache_type: str) -> int:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    _, env_name, default = _cache_sections()[cache_type]
    return int(os.getenv(env_name, str(default)))


def _parse_cache_created_at(value: str) -> datetime:
    created_at = datetime.fromisoformat(value)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at


def _shorten(value: str, limit: int = 120) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _cache_payload_label(cache_type: str, payload: dict[str, Any]) -> tuple[str, str]:
    if cache_type == "macro_context":
        return payload.get("scope", "macro context"), payload.get("summary", "")
    if cache_type == "behavior_framework":
        return payload.get("scenario_type", "behavior framework"), "; ".join(payload.get("principles", [])[:2])
    if cache_type == "company_profile":
        return payload.get("company_name", "company profile"), payload.get("business_model", "")
    if cache_type == "event_context":
        label = payload.get("company_name", "event context")
        return label, payload.get("event_summary", "")
    if cache_type == "prompt_bundle":
        return payload.get("company_name", "prompt bundle"), payload.get("global_market_situation_prompt", "")
    if cache_type == "final_simulation":
        return payload.get("company", "final simulation"), payload.get("event_summary", "")
    if cache_type == "multi_company_comparison":
        companies = payload.get("companies", [])
        names = ", ".join(item.get("company", "") for item in companies if isinstance(item, dict))
        return names or "multi-company comparison", payload.get("event_summary", "")
    if cache_type == "interaction_graph":
        return "interaction graph", payload.get("event_summary", "")
    if cache_type == "round_simulation":
        return "round simulation", payload.get("final_market_state", "")
    if cache_type == "scenario_branches":
        base_case = payload.get("base_case", {})
        return "scenario branches", base_case.get("core_assumption", "") if isinstance(base_case, dict) else ""
    return cache_type, ""


def list_cache_entries() -> list[dict[str, Any]]:
    ensure_app_dirs()
    now = datetime.now(timezone.utc)
    entries: list[dict[str, Any]] = []
    for cache_type, (directory, _, _) in _cache_sections().items():
        ttl_hours = cache_ttl_hours(cache_type)
        for path in sorted(directory.glob("*.json")):
            try:
                cached = read_json(path)
                payload = cached.get("payload", {})
                created_at = _parse_cache_created_at(cached["created_at"])
                expires_at = created_at + timedelta(hours=ttl_hours)
                label, summary = _cache_payload_label(cache_type, payload if isinstance(payload, dict) else {})
                entries.append(
                    {
                        "cache_type": cache_type,
                        "filename": path.name,
                        "label": _shorten(label, 80),
                        "summary": _shorten(summary),
                        "created_at": created_at.isoformat(),
                        "expires_at": expires_at.isoformat(),
                        "ttl_hours": ttl_hours,
                        "age_seconds": int((now - created_at).total_seconds()),
                        "expired": now > expires_at,
                        "size_bytes": path.stat().st_size,
                    }
                )
            except Exception as exc:
                entries.append(
                    {
                        "cache_type": cache_type,
                        "filename": path.name,
                        "label": "Unreadable cache file",
                        "summary": str(exc),
                        "created_at": "",
                        "expires_at": "",
                        "ttl_hours": ttl_hours,
                        "age_seconds": 0,
                        "expired": True,
                        "size_bytes": path.stat().st_size if path.exists() else 0,
                    }
                )
    entries.sort(key=lambda item: (item["cache_type"], item["label"], item["filename"]))
    return entries


def cache_entry_detail(cache_type: str, filename: str) -> dict[str, Any]:
    path = _resolve_cache_json_path(cache_type, filename)
    data = read_json(path)
    return {
        "entry": next(
            (entry for entry in list_cache_entries() if entry["cache_type"] == cache_type and entry["filename"] == path.name),
            None,
        ),
        "data": data,
    }


def restore_cache_entry(cache_type: str, filename: str, data: dict[str, Any]) -> bool:
    """Restore one cache file without overwriting different runtime data.

    Returns True when a file was created and False when the exact same file
    was already present. This makes a backup upload safe to retry after a
    dropped connection while refusing to replace newer cache content.
    """
    if cache_type not in _cache_sections():
        raise ValueError(f"Unknown cache type: {cache_type}")
    if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
        raise ValueError("Invalid cache filename.")
    if Path(filename).suffix != ".json":
        raise ValueError("Only JSON cache files can be restored.")
    if not isinstance(data, dict) or not isinstance(data.get("created_at"), str) or "payload" not in data:
        raise ValueError("Invalid cache data.")
    _parse_cache_created_at(data["created_at"])

    ensure_app_dirs()
    path = _cache_sections()[cache_type][0] / filename
    root = _cache_sections()[cache_type][0].resolve()
    resolved = path.resolve()
    if root != resolved.parent:
        raise ValueError("Cache path escaped its section directory.")
    if path.exists():
        if read_json(path) == data:
            return False
        raise FileExistsError(f"Refusing to replace existing cache entry: {cache_type}/{filename}")
    write_json(path, data)
    return True


def delete_cache_entry(cache_type: str, filename: str) -> None:
    path = _resolve_cache_json_path(cache_type, filename)
    path.unlink(missing_ok=True)


def _resolve_cache_json_path(cache_type: str, filename: str) -> Path:
    if cache_type not in _cache_sections():
        raise ValueError(f"Unknown cache type: {cache_type}")
    if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
        raise ValueError("Invalid cache filename.")
    path = _cache_sections()[cache_type][0] / filename
    if path.suffix != ".json":
        raise ValueError("Only JSON cache files can be inspected.")
    root = _cache_sections()[cache_type][0].resolve()
    resolved = path.resolve()
    if root != resolved.parent:
        raise ValueError("Cache path escaped its section directory.")
    if not resolved.exists():
        raise FileNotFoundError(filename)
    return resolved


def safe_filename(value: str, max_length: int = 80) -> str:
    keep = []
    for char in value.strip():
        if char.isalnum() or char in ("-", "_"):
            keep.append(char)
        elif char.isspace():
            keep.append("_")
    name = "".join(keep).strip("_") or "simulation"
    return name[:max_length]


def default_output_path(company_name: str, extension: str) -> Path:
    ensure_app_dirs()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_filename(company_name)}_{timestamp}.{extension.lstrip('.')}"
    return OUTPUT_DIR / filename
