from __future__ import annotations

import re
from typing import Any


_KNOWN_KEY_ALIASES = {
    "policy_supply_shock_case": "policy_or_supply_shock_case",
    "policy_or_supply_shock": "policy_or_supply_shock_case",
}


def normalize_schema_keys(data: Any) -> Any:
    if isinstance(data, list):
        return [normalize_schema_keys(item) for item in data]
    if not isinstance(data, dict):
        return data

    normalized: dict[str, Any] = {}
    exact_keys = {key for key in data if isinstance(key, str)}
    for key, value in data.items():
        if not isinstance(key, str):
            normalized[key] = normalize_schema_keys(value)
            continue

        normalized_key = _normalize_key(key)
        normalized_value = normalize_schema_keys(value)
        if normalized_key not in normalized:
            normalized[normalized_key] = normalized_value
            continue

        # If both an exact snake_case key and a variant are present, keep the
        # exact key's value. This avoids a malformed duplicate overriding a
        # valid structured-output field.
        if key in exact_keys and key == normalized_key:
            normalized[normalized_key] = normalized_value

    return normalized


def _normalize_key(key: str) -> str:
    text = key.strip()
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = text.replace("/", "_or_")
    text = text.replace("-", "_")
    text = re.sub(r"[^0-9A-Za-z_]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_").lower()
    return _KNOWN_KEY_ALIASES.get(text, text)
