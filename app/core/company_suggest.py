from __future__ import annotations

import re
import unicodedata

from app.utils.file_utils import list_cache_entries


DEFAULT_PRESET_COMPANIES = [
    "NVIDIA",
    "SK hynix",
    "Samsung Electronics",
    "TSMC",
    "Google",
    "Microsoft",
    "Apple",
]

_COMPANY_ALIASES: dict[str, tuple[str, ...]] = {
    "NVIDIA": ("nvidia", "엔비디아"),
    "SK hynix": ("sk hynix", "skhynix", "hynix", "하이닉스", "sk하이닉스"),
    "Samsung Electronics": ("samsung electronics", "samsung", "삼성전자", "삼성"),
    "TSMC": ("tsmc",),
    "Google": ("google", "alphabet", "구글", "알파벳"),
    "Microsoft": ("microsoft", "마이크로소프트"),
    "Apple": ("apple", "애플"),
}


def known_companies() -> list[str]:
    """Presets plus every company seen in active company profile caches, presets first."""
    names: dict[str, None] = dict.fromkeys(DEFAULT_PRESET_COMPANIES)
    try:
        entries = list_cache_entries()
    except Exception:
        entries = []
    for entry in entries:
        if entry.get("cache_type") != "company_profile" or entry.get("cache_state") != "active":
            continue
        for company in entry.get("candidate_companies", []) or []:
            cleaned = str(company).strip()
            if cleaned and cleaned.casefold() not in {name.casefold() for name in names}:
                names[cleaned] = None
    return list(names)


def suggest_companies(event: str, known: list[str] | None = None) -> list[str]:
    """Return known companies directly mentioned in the event text, preset order first.

    Pure text matching: no AI call. Latin aliases match on word boundaries so "Apple"
    does not fire inside "pineapple"; Korean aliases match as substrings because
    particles attach directly to names ("엔비디아가").
    """
    normalized = _normalize(event)
    if not normalized:
        return []
    suggestions: list[str] = []
    for company in known if known is not None else known_companies():
        aliases = (*_COMPANY_ALIASES.get(company, ()), company.casefold())
        if any(_matches(normalized, _normalize(alias)) for alias in aliases if alias.strip()):
            suggestions.append(company)
    return suggestions


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(normalized.split())


def _matches(normalized_event: str, alias: str) -> bool:
    if not alias:
        return False
    if re.fullmatch(r"[0-9a-z .&-]+", alias):
        pattern = r"(?<![0-9a-z])" + re.escape(alias) + r"(?![0-9a-z])"
        return re.search(pattern, normalized_event) is not None
    return alias in normalized_event
