from __future__ import annotations

import importlib.metadata
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from app.utils.api_credentials import has_usable_api_key


def collect_runtime_diagnostics() -> dict[str, Any]:
    load_dotenv()
    openai_version = ""
    openai_installed = False
    try:
        openai_version = importlib.metadata.version("openai")
        openai_installed = True
    except importlib.metadata.PackageNotFoundError:
        pass

    return {
        "python_executable": sys.executable,
        "python_prefix": sys.prefix,
        "python_base_prefix": sys.base_prefix,
        "venv_active": Path(sys.prefix).resolve() != Path(sys.base_prefix).resolve(),
        "virtual_env": os.getenv("VIRTUAL_ENV", ""),
        "openai_installed": openai_installed,
        "openai_version": openai_version,
        "openai_api_key_configured": has_usable_api_key(os.getenv("OPENAI_API_KEY")),
        "api_base_url": os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com (default)",
        "api_style": os.getenv("OPENAI_API_STYLE", "").strip()
        or ("chat" if os.getenv("OPENAI_BASE_URL", "").strip() else "responses"),
        "default_model": os.getenv("DEFAULT_MODEL", "gpt-5.4-mini"),
        "high_quality_model": os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5"),
        "working_directory": os.getcwd(),
        # Pipeline sizing knobs so the UI can estimate uncached call counts honestly.
        "competitor_link_max": _int_env("COMPETITOR_LINK_MAX", 4),
        "ecosystem_cluster_max": _int_env("ECOSYSTEM_CLUSTER_MAX", 3),
        "round_sim_rounds": _int_env("ROUND_SIM_ROUNDS", 5),
        "round_sim_max_actors": _int_env("ROUND_SIM_MAX_ACTORS", 10),
        "round_sim_multi_agent": os.getenv("ROUND_SIM_MULTI_AGENT", "1").strip().lower()
        not in {"0", "false", "no"},
    }


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default
