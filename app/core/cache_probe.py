"""Read-only cache probe: estimate how many AI calls a run would actually make.

Independent layers (macro, behavior, profiles, event contexts, casting) are checked
against their exact cache keys, so their hit/miss status is definitive. Chained
synthesis layers (simulations, consensus, comparison, graph, rounds, scenarios)
depend on content hashes of upstream outputs, so instead of replicating the whole
hash chain we predict them from run history: if the same event/companies completed
within the synthesis TTL, those layers are expected to hit. Never calls any AI.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.utils.file_utils import (
    BEHAVIOR_FRAMEWORK_CACHE_DIR,
    CLASSIFICATION_CACHE_DIR,
    COMPANY_PROFILE_CACHE_DIR,
    EVENT_CONTEXT_CACHE_DIR,
    MACRO_CONTEXT_CACHE_DIR,
    cache_key,
    cache_ttl_hours,
    load_event_registry,
    read_json,
)
from app.utils.history import list_run_history


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def _cache_active(directory: Path, key: str, cache_type: str) -> bool:
    path = directory / f"{key}.json"
    if not path.exists():
        return False
    try:
        created = datetime.fromisoformat(read_json(path)["created_at"])
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) <= created + timedelta(hours=cache_ttl_hours(cache_type))


def _cached_payload(directory: Path, key: str) -> dict[str, Any] | None:
    path = directory / f"{key}.json"
    if not path.exists():
        return None
    try:
        data = read_json(path)
        payload = data.get("payload")
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _recent_matching_run(event: str, companies: list[str], within_hours: int = 24) -> bool:
    """True when the same event with (at least) these companies completed recently."""
    target_event = _normalize(event)
    wanted = {company.casefold() for company in companies}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=within_hours)
    for entry in list_run_history(limit=200):
        if entry.get("result_type") not in {"multi_company_comparison", "single_simulation", "simulation"}:
            continue
        if _normalize(str(entry.get("event", ""))) != target_event:
            continue
        entry_companies = {str(name).casefold() for name in entry.get("companies", [])}
        if not wanted.issubset(entry_companies):
            continue
        try:
            created = datetime.fromisoformat(str(entry.get("created_at", "")))
        except ValueError:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created >= cutoff:
            return True
    return False


def estimate_cache_plan(
    company_names: list[str],
    event: str,
    mode: str = "fast",
    language: str = "default",
    round_count: int | None = None,
    competitor_max: int | None = None,
    ecosystem_max: int | None = None,
    auto_select: bool = False,
) -> dict[str, Any]:
    from app.core.controller import AppController

    companies: list[str] = []
    seen: set[str] = set()
    for name in company_names:
        cleaned = name.strip()
        if cleaned and cleaned.casefold() not in seen:
            seen.add(cleaned.casefold())
            companies.append(cleaned)
    event = event.strip()
    n = len(companies)
    if not event or n == 0:
        return {"stages": [], "total_calls": 0, "live_calls": 0, "cached_calls": 0}

    competitor_max = max(0, _int_env("COMPETITOR_LINK_MAX", 4)) if competitor_max is None else max(0, competitor_max)
    ecosystem_max = max(0, _int_env("ECOSYSTEM_CLUSTER_MAX", 3)) if ecosystem_max is None else max(0, ecosystem_max)
    rounds = max(1, round_count) if round_count else max(1, _int_env("ROUND_SIM_ROUNDS", 5))
    max_actors = max(2, _int_env("ROUND_SIM_MAX_ACTORS", 10))
    multi_agent = os.getenv("ROUND_SIM_MULTI_AGENT", "1").strip().lower() not in {"0", "false", "no"}
    similarity_enabled = os.getenv("EVENT_SIMILARITY", "1").strip().lower() not in {"0", "false", "no"}

    # Canonical event: exact normalized registry match is free; otherwise one LLM
    # similarity call happens when the registry has candidates.
    registry = load_event_registry()
    normalized = _normalize(event)
    canonical = next(
        (str(entry["event"]) for entry in registry if _normalize(str(entry["event"])) == normalized),
        None,
    )
    effective_event = canonical or event

    stages: list[dict[str, Any]] = []

    def add(stage: str, calls: int, cached: bool, basis: str = "exact") -> None:
        stages.append({"stage": stage, "calls": calls, "cached": cached if calls else True, "basis": basis})

    if similarity_enabled and canonical is None and registry:
        add("event similarity match", 1, False)
    else:
        add("event similarity match", 0, True)

    if auto_select:
        add(
            "company discovery",
            1,
            _cache_active(CLASSIFICATION_CACHE_DIR, cache_key("discovery", effective_event, language), "classification"),
        )

    company_scope = "|".join(sorted(companies))
    competitors_count = competitor_max
    clusters_count = ecosystem_max
    if n > 1:
        cls_hit = _cache_active(
            CLASSIFICATION_CACHE_DIR, cache_key(company_scope, effective_event, language), "classification"
        )
        add("sector classification", 1, cls_hit)
        if competitor_max > 0:
            comp_key = cache_key("competitors", company_scope, effective_event, language)
            comp_hit = _cache_active(CLASSIFICATION_CACHE_DIR, comp_key, "classification")
            add("competitor discovery", 1, comp_hit)
            payload = _cached_payload(CLASSIFICATION_CACHE_DIR, comp_key)
            if payload is not None:
                competitors_count = min(len(payload.get("competitors", [])), competitor_max)
        if ecosystem_max > 0:
            eco_key = cache_key("ecosystem", company_scope, effective_event, language)
            eco_hit = _cache_active(CLASSIFICATION_CACHE_DIR, eco_key, "classification")
            add("ecosystem mapping", 1, eco_hit)
            payload = _cached_payload(CLASSIFICATION_CACHE_DIR, eco_key)
            if payload is not None:
                clusters_count = min(len(payload.get("clusters", [])), ecosystem_max)
    else:
        competitors_count = 0
        clusters_count = 0

    add(
        "macro context",
        1,
        _cache_active(MACRO_CONTEXT_CACHE_DIR, cache_key("global_corporate_markets", language), "macro_context"),
    )
    scenario_type = AppController._scenario_type(effective_event)
    add(
        "behavior framework",
        1,
        _cache_active(BEHAVIOR_FRAMEWORK_CACHE_DIR, cache_key(scenario_type, language), "behavior_framework"),
    )
    profile_hits = sum(
        _cache_active(COMPANY_PROFILE_CACHE_DIR, cache_key(company, language), "company_profile")
        for company in companies
    )
    add("company profiles", n, profile_hits == n)
    stages[-1]["hit_count"] = profile_hits
    event_hits = sum(
        _cache_active(EVENT_CONTEXT_CACHE_DIR, cache_key(company, effective_event, language), "event_context")
        for company in companies
    )
    add("event research", n, event_hits == n)
    stages[-1]["hit_count"] = event_hits

    # Chained synthesis layers: predicted from run history, not exact keys.
    chained_cached = _recent_matching_run(effective_event, companies)
    add("company simulations", n, chained_cached, "history")
    if n > 1:
        add("consensus actors", competitors_count + clusters_count, chained_cached, "history")
        add("comparison", 1, chained_cached, "history")
        add("interaction graph", 1, chained_cached, "history")
        actors = min(n + competitors_count + clusters_count, max_actors)
        round_calls = rounds * actors + rounds + 2 if multi_agent else 1
        add("rounds", round_calls, chained_cached, "history")
        add("scenario branches", 1, chained_cached, "history")

    # Definitive savings from exact layers; predicted savings from history-based layers.
    total = sum(stage["calls"] for stage in stages)
    live = 0
    for stage in stages:
        if stage["calls"] == 0:
            continue
        if "hit_count" in stage:
            live += stage["calls"] - stage["hit_count"]
        elif not stage["cached"]:
            live += stage["calls"]
    return {
        "stages": stages,
        "total_calls": total,
        "live_calls": live,
        "cached_calls": total - live,
        "chained_predicted_from_history": chained_cached,
    }
