from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from app.utils.schema_normalizer import normalize_schema_keys


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()
CACHE_ROOT = PROJECT_ROOT / "cache"
PROMPT_CACHE_DIR = CACHE_ROOT / "prompt_bundles"
MACRO_CONTEXT_CACHE_DIR = CACHE_ROOT / "macro_contexts"
BEHAVIOR_FRAMEWORK_CACHE_DIR = CACHE_ROOT / "behavior_frameworks"
COMPANY_PROFILE_CACHE_DIR = CACHE_ROOT / "company_profiles"
EVENT_CONTEXT_CACHE_DIR = CACHE_ROOT / "event_contexts"
EVENT_EVIDENCE_CACHE_DIR = CACHE_ROOT / "event_evidence"
EVENT_JUDGMENT_CACHE_DIR = CACHE_ROOT / "event_judgments"
SIMULATION_CACHE_DIR = CACHE_ROOT / "simulations"
COMPARISON_CACHE_DIR = CACHE_ROOT / "comparisons"
INTERACTION_GRAPH_CACHE_DIR = CACHE_ROOT / "interaction_graphs"
BASE_VALUE_CHAIN_CACHE_DIR = CACHE_ROOT / "base_value_chains"
EVENT_GRAPH_OVERLAY_CACHE_DIR = CACHE_ROOT / "event_graph_overlays"
ROUND_SIMULATION_CACHE_DIR = CACHE_ROOT / "round_simulations"
SCENARIO_BRANCH_CACHE_DIR = CACHE_ROOT / "scenario_branches"
OUTPUT_DIR = PROJECT_ROOT / "outputs"

T = TypeVar("T", bound=BaseModel)


def ensure_app_dirs() -> None:
    for path in (
        PROMPT_CACHE_DIR,
        MACRO_CONTEXT_CACHE_DIR,
        BEHAVIOR_FRAMEWORK_CACHE_DIR,
        COMPANY_PROFILE_CACHE_DIR,
        EVENT_CONTEXT_CACHE_DIR,
        EVENT_EVIDENCE_CACHE_DIR,
        EVENT_JUDGMENT_CACHE_DIR,
        SIMULATION_CACHE_DIR,
        COMPARISON_CACHE_DIR,
        INTERACTION_GRAPH_CACHE_DIR,
        BASE_VALUE_CHAIN_CACHE_DIR,
        EVENT_GRAPH_OVERLAY_CACHE_DIR,
        ROUND_SIMULATION_CACHE_DIR,
        SCENARIO_BRANCH_CACHE_DIR,
        OUTPUT_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)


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
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def parse_model(model_type: type[T], data: Any) -> T:
    return model_type.model_validate(normalize_schema_keys(data))


def write_cache(
    path: Path,
    payload: BaseModel | dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> None:
    data = model_to_dict(payload) if isinstance(payload, BaseModel) else payload
    cache_data: dict[str, Any] = {
        "created_at": utc_now_iso(),
        "payload": data,
    }
    if metadata:
        cache_data["metadata"] = metadata
    write_json(path, cache_data)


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
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _cache_sections() -> dict[str, tuple[Path, str, int]]:
    return {
        "macro_context": (MACRO_CONTEXT_CACHE_DIR, "MACRO_CONTEXT_TTL_HOURS", 24),
        "behavior_framework": (BEHAVIOR_FRAMEWORK_CACHE_DIR, "BEHAVIOR_FRAMEWORK_TTL_HOURS", 720),
        "company_profile": (COMPANY_PROFILE_CACHE_DIR, "COMPANY_PROFILE_TTL_HOURS", 168),
        "event_context": (EVENT_CONTEXT_CACHE_DIR, "EVENT_CONTEXT_TTL_HOURS", 24),
        "event_evidence": (EVENT_EVIDENCE_CACHE_DIR, "EVENT_EVIDENCE_TTL_HOURS", 24),
        "event_judgment": (EVENT_JUDGMENT_CACHE_DIR, "EVENT_JUDGMENT_TTL_HOURS", 24),
        "prompt_bundle": (PROMPT_CACHE_DIR, "CACHE_TTL_HOURS", 24),
        "final_simulation": (SIMULATION_CACHE_DIR, "CACHE_TTL_HOURS", 24),
        "multi_company_comparison": (COMPARISON_CACHE_DIR, "COMPARISON_TTL_HOURS", 24),
        "interaction_graph": (INTERACTION_GRAPH_CACHE_DIR, "INTERACTION_GRAPH_TTL_HOURS", 24),
        "base_value_chain": (BASE_VALUE_CHAIN_CACHE_DIR, "BASE_VALUE_CHAIN_TTL_HOURS", 168),
        "event_graph_overlay": (EVENT_GRAPH_OVERLAY_CACHE_DIR, "EVENT_GRAPH_OVERLAY_TTL_HOURS", 24),
        "round_simulation": (ROUND_SIMULATION_CACHE_DIR, "ROUND_SIMULATION_TTL_HOURS", 24),
        "scenario_branches": (SCENARIO_BRANCH_CACHE_DIR, "SCENARIO_BRANCH_TTL_HOURS", 24),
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
    if cache_type == "event_evidence":
        label = payload.get("company_name", "event evidence")
        return label, payload.get("event_summary", "")
    if cache_type == "event_judgment":
        label = payload.get("company_name", "event judgment")
        summary = "; ".join(payload.get("pressure_points", [])[:2])
        return label, summary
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
    if cache_type == "base_value_chain":
        companies = ", ".join(str(item) for item in payload.get("companies", []))
        return companies or "base value chain", payload.get("graph_scope", "")
    if cache_type == "event_graph_overlay":
        companies = ", ".join(str(item) for item in payload.get("companies", []))
        return companies or "event graph overlay", payload.get("event_summary", "")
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
                metadata = cached.get("metadata", {})
                created_at = _parse_cache_created_at(cached["created_at"])
                expires_at = created_at + timedelta(hours=ttl_hours)
                label, summary = _cache_payload_label(cache_type, payload if isinstance(payload, dict) else {})
                expired = now > expires_at
                remaining_seconds = max(0, int((expires_at - now).total_seconds()))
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
                        "remaining_seconds": remaining_seconds,
                        "expired": expired,
                        "reusable": not expired,
                        "cache_state": "archived" if expired else "active",
                        "status_reason": (
                            "TTL expired; retained for inspection only."
                            if expired
                            else "TTL valid; reusable when the request cache key matches."
                        ),
                        "request_signature": metadata.get("request_signature"),
                        "request_companies": metadata.get("companies", []),
                        "request_mode": metadata.get("mode", ""),
                        "request_language": metadata.get("language", ""),
                        "candidate_event": _cache_candidate_event(payload if isinstance(payload, dict) else {}, metadata),
                        "candidate_companies": _cache_candidate_companies(
                            cache_type,
                            payload if isinstance(payload, dict) else {},
                            metadata,
                        ),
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
                        "remaining_seconds": 0,
                        "expired": True,
                        "reusable": False,
                        "cache_state": "invalid",
                        "status_reason": "The cache file could not be read and will not be reused.",
                        "request_signature": None,
                        "request_companies": [],
                        "request_mode": "",
                        "request_language": "",
                        "candidate_event": "",
                        "candidate_companies": [],
                        "size_bytes": path.stat().st_size if path.exists() else 0,
                    }
                )
    entries.sort(key=lambda item: (item["cache_type"], item["label"], item["filename"]))
    return entries


def _cache_candidate_event(payload: dict[str, Any], metadata: dict[str, Any]) -> str:
    signature = metadata.get("request_signature")
    if isinstance(signature, dict) and signature.get("original_event"):
        return str(signature["original_event"])
    for key in ("event", "event_summary", "final_market_state"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    base_case = payload.get("base_case")
    if isinstance(base_case, dict):
        for key in ("core_assumption", "summary"):
            value = base_case.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _cache_candidate_companies(
    cache_type: str,
    payload: dict[str, Any],
    metadata: dict[str, Any],
) -> list[str]:
    metadata_companies = metadata.get("companies")
    if isinstance(metadata_companies, list):
        companies = [str(item).strip() for item in metadata_companies if str(item).strip()]
        if companies:
            return companies
    if cache_type in {"company_profile", "event_context", "event_evidence", "event_judgment"}:
        company = str(payload.get("company_name", "")).strip()
        return [company] if company else []
    if cache_type == "final_simulation":
        company = str(payload.get("company", "")).strip()
        return [company] if company else []
    if cache_type == "multi_company_comparison":
        return [
            str(item.get("company", "")).strip()
            for item in payload.get("companies", [])
            if isinstance(item, dict) and str(item.get("company", "")).strip()
        ]
    if cache_type == "interaction_graph":
        return [
            str(item.get("label", "")).strip()
            for item in payload.get("nodes", [])
            if isinstance(item, dict)
            and item.get("node_type") == "company"
            and str(item.get("label", "")).strip()
        ]
    if cache_type in {"base_value_chain", "event_graph_overlay"}:
        return [
            str(item).strip()
            for item in payload.get("companies", [])
            if str(item).strip()
        ]
    return []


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


def read_active_cache_payload(cache_type: str, filename: str) -> dict[str, Any] | None:
    path = _resolve_cache_json_path(cache_type, filename)
    entry = next(
        (
            item
            for item in list_cache_entries()
            if item["cache_type"] == cache_type and item["filename"] == path.name
        ),
        None,
    )
    if not entry or not entry.get("reusable"):
        return None
    data = read_json(path)
    payload = data.get("payload")
    return payload if isinstance(payload, dict) else None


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
