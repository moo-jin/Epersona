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


def coerce_enum_values(data: Any, schema: dict[str, Any]) -> Any:
    """Repair near-miss enum strings from weaker models against the JSON schema.

    Example: node_type "market" -> "market_segment", strength "Medium" -> "medium".
    Values that cannot be mapped are left untouched so validation still reports them.
    """
    defs = schema.get("$defs", {}) if isinstance(schema, dict) else {}
    return _coerce(data, schema, defs)


def _coerce(data: Any, schema: Any, defs: dict[str, Any]) -> Any:
    if not isinstance(schema, dict):
        return data
    if "$ref" in schema:
        ref_name = str(schema["$ref"]).rsplit("/", 1)[-1]
        return _coerce(data, defs.get(ref_name, {}), defs)
    for variant_key in ("anyOf", "oneOf", "allOf"):
        if variant_key in schema:
            for variant in schema[variant_key]:
                data = _coerce(data, variant, defs)
            return data

    enum_values = schema.get("enum")
    if isinstance(data, str) and isinstance(enum_values, list):
        allowed = [value for value in enum_values if isinstance(value, str)]
        if allowed and data not in allowed:
            return _match_enum(data, allowed)
        return data

    if isinstance(data, dict) and schema.get("properties"):
        properties = schema["properties"]
        return {
            key: _coerce(value, properties.get(key, {}), defs)
            for key, value in data.items()
        }
    if isinstance(data, list) and "items" in schema:
        return [_coerce(item, schema["items"], defs) for item in data]
    return data


def _match_enum(value: str, allowed: list[str]) -> str:
    normalized = _normalize_key(value)
    normalized_allowed = {_normalize_key(item): item for item in allowed}
    if normalized in normalized_allowed:
        return normalized_allowed[normalized]
    prefix_matches = [
        item
        for key, item in normalized_allowed.items()
        if key.startswith(normalized) or normalized.startswith(key)
    ]
    if len(prefix_matches) == 1:
        return prefix_matches[0]
    if "other" in allowed:
        return "other"
    return value


def _normalize_key(key: str) -> str:
    text = key.strip()
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    text = text.replace("/", "_or_")
    text = text.replace("-", "_")
    text = re.sub(r"[^0-9A-Za-z_]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_").lower()
    return _KNOWN_KEY_ALIASES.get(text, text)
