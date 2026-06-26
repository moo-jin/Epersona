from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()
CACHE_ROOT = PROJECT_ROOT / "cache"
PROMPT_CACHE_DIR = CACHE_ROOT / "prompt_bundles"
SIMULATION_CACHE_DIR = CACHE_ROOT / "simulations"
OUTPUT_DIR = PROJECT_ROOT / "outputs"

T = TypeVar("T", bound=BaseModel)


def ensure_app_dirs() -> None:
    for path in (PROMPT_CACHE_DIR, SIMULATION_CACHE_DIR, OUTPUT_DIR):
        path.mkdir(parents=True, exist_ok=True)


def cache_key(company_name: str, event: str, mode: str, language: str = "default") -> str:
    normalized = "\n".join(
        [
            company_name.strip().casefold(),
            event.strip().casefold(),
            mode.strip().casefold(),
            language.strip().casefold(),
        ]
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


def parse_model(model_type: type[T], data: Any) -> T:
    return model_type.model_validate(data)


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

    cached = read_json(path)
    created_at = datetime.fromisoformat(cached["created_at"])
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    expires_at = created_at + timedelta(hours=ttl_hours)
    if datetime.now(timezone.utc) > expires_at:
        return None

    return parse_model(model_type, cached["payload"])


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
