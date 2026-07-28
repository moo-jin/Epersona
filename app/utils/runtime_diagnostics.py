from __future__ import annotations

import importlib.metadata
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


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
        "openai_api_key_configured": bool(os.getenv("OPENAI_API_KEY")),
        "api_base_url": os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com (default)",
        "api_style": os.getenv("OPENAI_API_STYLE", "").strip()
        or ("chat" if os.getenv("OPENAI_BASE_URL", "").strip() else "responses"),
        "default_model": os.getenv("DEFAULT_MODEL", "gpt-5.4-mini"),
        "high_quality_model": os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5"),
        "working_directory": os.getcwd(),
    }
