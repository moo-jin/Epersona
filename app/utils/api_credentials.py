from __future__ import annotations

import os
import re

from dotenv import load_dotenv


_PLACEHOLDER_KEYS = {
    "api_key_here",
    "change_me",
    "changeme",
    "replace_me",
    "sk_your_api_key_here",
    "your_api_key",
    "your_api_key_here",
}


def api_key_configuration_error(value: str | None = None) -> str | None:
    """Return a safe operator-facing error for missing/example credentials.

    Provider keys are intentionally not format-validated because Epersona also
    supports OpenAI-compatible services whose keys do not start with ``sk-``.
    Only blank values and unmistakable template placeholders are rejected.
    """
    if value is None:
        load_dotenv()
        value = os.getenv("OPENAI_API_KEY", "")
    key = str(value or "").strip()
    if not key:
        return (
            "AI API 키가 설정되지 않았습니다. 운영자는 배포 환경의 "
            "OPENAI_API_KEY를 실제 키로 설정해 주세요."
        )
    normalized = re.sub(r"[^a-z0-9]+", "_", key.casefold()).strip("_")
    if normalized in _PLACEHOLDER_KEYS:
        return (
            "AI API 키가 예시 값으로 설정되어 있습니다. 운영자는 배포 환경의 "
            "OPENAI_API_KEY를 실제 키로 교체해 주세요."
        )
    return None


def has_usable_api_key(value: str | None = None) -> bool:
    return api_key_configuration_error(value) is None
