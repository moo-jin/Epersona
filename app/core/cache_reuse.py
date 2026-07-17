from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from app.core.schemas import CacheReuseDecision, CacheReuseShadowReport, EventContext, EventEvidence, ScenarioSignature
from app.utils.file_utils import list_cache_entries, parse_model, read_active_cache_payload


_CONCEPT_TERMS: dict[str, tuple[str, ...]] = {
    "supply_constraint": (
        "supply", "shortage", "capacity", "logistics", "inventory", "bottleneck", "scarcity", "tightness",
        "공급", "부족", "제약", "병목", "차질", "재고", "생산능력",
    ),
    "demand_growth": (
        "strong demand", "demand growth", "demand surge", "demand boom", "capex growth", "수요 강세", "수요 증가", "수요 급증",
    ),
    "demand_decline": (
        "weak demand", "demand decline", "slowdown", "demand drop", "수요 약세", "수요 감소", "둔화",
    ),
    "regulatory_shock": (
        "regulation", "export control", "ban", "tariff", "policy", "antitrust", "규제", "수출통제", "관세", "금지", "정책",
    ),
    "competitive_pressure": (
        "competitor", "price war", "market share", "substitute", "경쟁", "가격 전쟁", "점유율", "대체재",
    ),
    "financial_pressure": (
        "earnings", "margin", "cash flow", "debt", "profit", "cost pressure", "실적", "마진", "현금흐름", "부채", "수익성",
    ),
}

_DIRECTION_TERMS: dict[str, tuple[str, ...]] = {
    "worsening": ("worsen", "worsens", "worsening", "tighten", "tightens", "intensify", "심화", "악화", "강화", "확대"),
    "easing": ("ease", "eases", "easing", "recover", "improve", "완화", "해소", "개선", "회복"),
    "stable": ("remain", "remains", "stay", "stays", "stable", "unchanged", "유지", "안정", "변화 없음"),
}

_TIME_TERMS: dict[str, tuple[str, ...]] = {
    "immediate": ("immediate", "today", "this week", "즉시", "당장", "이번 주"),
    "short_term": ("short term", "near term", "this quarter", "단기", "이번 분기"),
    "medium_term": ("medium term", "next year", "중기", "내년"),
    "long_term": ("long term", "multi-year", "장기", "수년"),
}

_SCENARIO_TYPE_TERMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "supply constraint",
        ("supply", "shortage", "capacity", "logistics", "inventory", "공급", "부족", "병목", "물류", "재고"),
    ),
    (
        "regulatory shock",
        ("regulation", "export control", "ban", "tariff", "policy", "antitrust", "규제", "수출통제", "관세", "정책"),
    ),
    (
        "demand shock",
        ("demand", "slowdown", "boom", "surge", "capex", "수요", "둔화", "급증", "설비투자"),
    ),
    (
        "competitive pressure",
        ("competitor", "price war", "new product", "market share", "경쟁", "가격 전쟁", "신제품", "점유율"),
    ),
    (
        "financial pressure",
        ("earnings", "margin", "cash flow", "debt", "profit", "실적", "마진", "현금흐름", "부채", "이익"),
    ),
)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "in", "is", "it", "of", "on",
    "or", "that", "the", "this", "to", "while", "with", "강한", "가운데", "대한", "되는", "에서", "으로", "있다", "하는",
}

_CACHE_TYPES = (
    "macro_context",
    "behavior_framework",
    "company_profile",
    "event_evidence",
    "event_judgment",
    "final_simulation",
    "multi_company_comparison",
    "interaction_graph",
    "round_simulation",
    "scenario_branches",
)

_FACT_CACHE_TYPES = {"macro_context", "behavior_framework", "company_profile", "event_evidence"}
_COMPANY_CACHE_TYPES = {"company_profile", "event_evidence", "event_judgment", "final_simulation"}
_MULTI_CACHE_TYPES = {
    "multi_company_comparison",
    "interaction_graph",
    "round_simulation",
    "scenario_branches",
}

CACHE_REUSE_CONTRACTS: dict[str, dict[str, Any]] = {
    "macro_context": {"semantic_hard": False, "warm_fields": []},
    "behavior_framework": {"semantic_hard": False, "warm_fields": []},
    "company_profile": {"semantic_hard": False, "warm_fields": []},
    "event_evidence": {
        "semantic_hard": True,
        "warm_fields": ["affected_segments", "evidence_summary"],
        "recompute_fields": ["event_summary", "affected_segments", "evidence_summary"],
    },
    "event_judgment": {"semantic_hard": False, "warm_fields": []},
    "final_simulation": {"semantic_hard": False, "warm_fields": []},
    "multi_company_comparison": {"semantic_hard": False, "warm_fields": []},
    "interaction_graph": {"semantic_hard": False, "warm_fields": []},
    "round_simulation": {"semantic_hard": False, "warm_fields": []},
    "scenario_branches": {"semantic_hard": False, "warm_fields": []},
}


def normalize_event_text(event: str) -> str:
    normalized = unicodedata.normalize("NFKC", event).casefold()
    # Keep dots only between digits (e.g. "5.5", "3.2nm"); sentence punctuation must not change identity.
    normalized = re.sub(r"(?<![0-9])\.|\.(?![0-9])", " ", normalized)
    normalized = re.sub(r"[^0-9a-z가-힣.+-]+", " ", normalized)
    return " ".join(normalized.split())


def classify_scenario_type(event: str) -> str:
    normalized = normalize_event_text(event)
    for scenario_type, terms in _SCENARIO_TYPE_TERMS:
        if any(term in normalized for term in terms):
            return scenario_type
    return "general corporate event response"


def build_scenario_signature(
    event: str,
    companies: Iterable[str],
    mode: str = "fast",
    language: str = "default",
) -> ScenarioSignature:
    normalized = normalize_event_text(event)
    concepts = sorted(_extract_concepts(normalized))
    directions = sorted(_extract_matches(normalized, _DIRECTION_TERMS))
    horizons = sorted(_extract_matches(normalized, _TIME_TERMS))
    entities = sorted(_extract_entities(event, normalized, concepts, directions))
    normalized_companies = sorted(
        {company.strip() for company in companies if company.strip()},
        key=str.casefold,
    )
    return ScenarioSignature(
        original_event=event.strip(),
        normalized_event=normalized,
        scenario_type=classify_scenario_type(event),
        concepts=concepts,
        entities=entities,
        directions=directions,
        time_horizon=horizons[0] if len(horizons) == 1 else "unspecified",
        companies=normalized_companies,
        mode="high_quality" if mode == "high_quality" else "fast",
        language="english" if language == "english" else "default",
    )


def compare_scenario_signatures(left: ScenarioSignature, right: ScenarioSignature) -> tuple[float, list[str]]:
    if left.normalized_event == right.normalized_event:
        return 1.0, []

    conflicts: list[str] = []
    if _has_opposite(left.directions, right.directions, "worsening", "easing"):
        conflicts.append("event direction changed")
    if _has_opposite(left.concepts, right.concepts, "demand_growth", "demand_decline"):
        conflicts.append("demand direction changed")
    if left.scenario_type != right.scenario_type:
        conflicts.append("scenario type changed")

    score = 0.0
    if left.scenario_type == right.scenario_type:
        score += 0.30
    score += 0.30 * _jaccard(left.concepts, right.concepts)
    score += 0.25 * _jaccard(left.entities, right.entities)
    score += 0.10 * _optional_jaccard(left.directions, right.directions)
    if left.time_horizon == right.time_horizon:
        score += 0.05
    if conflicts:
        score = min(score, 0.79 if len(conflicts) == 1 else 0.54)
    return round(min(1.0, score), 3), conflicts


def evaluate_cache_reuse_shadow(
    event: str,
    companies: Iterable[str],
    mode: str = "fast",
    language: str = "default",
    bypass_cache: bool = False,
    semantic_reuse: bool | None = None,
) -> CacheReuseShadowReport:
    signature = build_scenario_signature(event, companies, mode, language)
    semantic_reuse = semantic_cache_reuse_enabled() if semantic_reuse is None else semantic_reuse
    effective_semantic_reuse = semantic_reuse and not bypass_cache
    entries = [entry for entry in list_cache_entries() if entry.get("cache_state") == "active"]
    decisions: list[CacheReuseDecision] = []

    cache_types = [
        cache_type
        for cache_type in _CACHE_TYPES
        if len(signature.companies) > 1 or cache_type not in _MULTI_CACHE_TYPES
    ]
    for cache_type in cache_types:
        targets = (
            signature.companies
            if cache_type in _COMPANY_CACHE_TYPES
            else [", ".join(signature.companies) or "request"]
        )
        for target in targets:
            decisions.append(
                _decide_for_target(
                    cache_type,
                    target,
                    signature,
                    entries,
                    effective_semantic_reuse,
                )
            )

    counts = {
        decision: sum(item.decision == decision for item in decisions)
        for decision in ("hard", "warm", "miss")
    }
    return CacheReuseShadowReport(
        bypass_cache_requested=bypass_cache,
        semantic_reuse_enabled=effective_semantic_reuse,
        signature=signature,
        decisions=decisions,
        hard_count=counts["hard"],
        warm_count=counts["warm"],
        miss_count=counts["miss"],
    )


def cache_request_metadata(signature: ScenarioSignature) -> dict[str, Any]:
    return {
        "request_signature": signature.model_dump(mode="json"),
        "companies": signature.companies,
        "mode": signature.mode,
        "language": signature.language,
    }


def semantic_cache_reuse_enabled() -> bool:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    return os.getenv("SEMANTIC_CACHE_REUSE", "true").strip().casefold() not in {"0", "false", "no", "off"}


def load_semantic_event_evidence(decision: CacheReuseDecision) -> EventEvidence | None:
    if decision.cache_type != "event_evidence" or decision.application != "full_reuse":
        return None
    payload = _read_event_cache_payload("event_evidence", decision.matched_filename)
    if payload is not None:
        try:
            return parse_model(EventEvidence, payload)
        except Exception:
            return None
    payload = _read_event_cache_payload("event_context", decision.matched_filename)
    if payload is None:
        return None
    try:
        return parse_model(EventContext, payload).to_evidence()
    except Exception:
        return None


def build_warm_event_reference(decision: CacheReuseDecision) -> dict[str, Any] | None:
    if decision.cache_type != "event_evidence" or decision.application != "warm_reference":
        return None
    payload = _read_event_cache_payload("event_evidence", decision.matched_filename)
    if payload is None:
        payload = _read_event_cache_payload("event_context", decision.matched_filename)
    if payload is None:
        return None
    contract = CACHE_REUSE_CONTRACTS["event_evidence"]
    reference = {
        field: payload.get(field)
        for field in contract["warm_fields"]
        if payload.get(field)
    }
    if not reference:
        return None
    return {
        "source_cache_file": decision.matched_filename,
        "similarity": decision.similarity,
        "reusable_fields": reference,
        "must_recompute": contract["recompute_fields"],
    }


def _read_event_cache_payload(cache_type: str, filename: str) -> dict[str, Any] | None:
    try:
        return read_active_cache_payload(cache_type, filename)
    except (FileNotFoundError, ValueError):
        return None


def find_reuse_decision(
    report: CacheReuseShadowReport,
    cache_type: str,
    target: str,
) -> CacheReuseDecision | None:
    target_key = target.casefold()
    return next(
        (
            decision
            for decision in report.decisions
            if decision.cache_type == cache_type and decision.target.casefold() == target_key
        ),
        None,
    )


def _decide_for_target(
    cache_type: str,
    target: str,
    signature: ScenarioSignature,
    entries: list[dict[str, Any]],
    semantic_reuse: bool,
) -> CacheReuseDecision:
    candidate_types = {cache_type}
    if cache_type == "event_evidence":
        candidate_types.add("event_context")
    candidates = [entry for entry in entries if entry.get("cache_type") in candidate_types]
    candidates = [
        entry
        for entry in candidates
        if _candidate_scope_matches(cache_type, target, signature, entry)
    ]

    if cache_type == "macro_context":
        return _stable_decision(
            cache_type,
            target,
            candidates,
            "Fresh macro facts are event-independent within their TTL.",
        )
    if cache_type == "company_profile":
        return _stable_decision(cache_type, target, candidates, "Fresh company facts match the selected company.")
    if cache_type == "behavior_framework":
        matching = [
            entry
            for entry in candidates
            if _candidate_scenario_type(entry) == signature.scenario_type
        ]
        return _stable_decision(cache_type, target, matching, "The behavior framework matches the scenario type.")

    scored: list[tuple[float, list[str], dict[str, Any]]] = []
    for entry in candidates:
        candidate_signature = _entry_signature(entry, signature)
        if candidate_signature is None:
            continue
        score, conflicts = compare_scenario_signatures(signature, candidate_signature)
        scored.append((score, conflicts, entry))

    if not scored:
        return CacheReuseDecision(
            cache_type=cache_type,
            target=target,
            decision="miss",
            application="recompute",
            similarity=0.0,
            reason="No active cache with compatible request metadata or event content was found.",
            recompute_parts=_recompute_parts(cache_type),
        )

    score, conflicts, entry = max(scored, key=lambda item: item[0])
    decision = _semantic_decision(cache_type, score, conflicts)
    application = _decision_application(cache_type, decision, semantic_reuse)
    reason = _decision_reason(cache_type, decision, score, conflicts)
    return CacheReuseDecision(
        cache_type=cache_type,
        target=target,
        decision=decision,
        application=application,
        similarity=score,
        matched_filename=str(entry.get("filename", "")),
        matched_label=str(entry.get("label", "")),
        reason=reason,
        reusable_parts=_reusable_parts(cache_type, decision),
        recompute_parts=_recompute_parts(cache_type) if decision != "hard" else [],
    )


def _stable_decision(
    cache_type: str,
    target: str,
    candidates: list[dict[str, Any]],
    reason: str,
) -> CacheReuseDecision:
    if not candidates:
        return CacheReuseDecision(
            cache_type=cache_type,
            target=target,
            decision="miss",
            application="recompute",
            similarity=0.0,
            reason="No active cache matched this stable context scope.",
            recompute_parts=_recompute_parts(cache_type),
        )
    entry = candidates[0]
    return CacheReuseDecision(
        cache_type=cache_type,
        target=target,
        decision="hard",
        application="exact_only",
        similarity=1.0,
        matched_filename=str(entry.get("filename", "")),
        matched_label=str(entry.get("label", "")),
        reason=reason,
        reusable_parts=_reusable_parts(cache_type, "hard"),
    )


def _candidate_scope_matches(
    cache_type: str,
    target: str,
    signature: ScenarioSignature,
    entry: dict[str, Any],
) -> bool:
    entry_language = str(entry.get("request_language", ""))
    if entry_language and entry_language != signature.language:
        return False
    entry_mode = str(entry.get("request_mode", ""))
    if cache_type not in _FACT_CACHE_TYPES and entry_mode and entry_mode != signature.mode:
        return False
    candidate_companies = {str(item).casefold() for item in entry.get("candidate_companies", [])}
    if cache_type in _COMPANY_CACHE_TYPES:
        return target.casefold() in candidate_companies or target.casefold() == str(entry.get("label", "")).casefold()
    if cache_type in _MULTI_CACHE_TYPES:
        return candidate_companies == {item.casefold() for item in signature.companies}
    return True


def _candidate_scenario_type(entry: dict[str, Any]) -> str:
    request_signature = entry.get("request_signature")
    if isinstance(request_signature, dict) and request_signature.get("scenario_type"):
        return str(request_signature["scenario_type"])
    label = str(entry.get("label", ""))
    return classify_scenario_type(label)


def _entry_signature(entry: dict[str, Any], request: ScenarioSignature) -> ScenarioSignature | None:
    raw_signature = entry.get("request_signature")
    if isinstance(raw_signature, dict):
        try:
            return ScenarioSignature.model_validate(raw_signature)
        except Exception:
            pass
    candidate_event = str(entry.get("candidate_event", "")).strip()
    if not candidate_event:
        return None
    return build_scenario_signature(
        candidate_event,
        entry.get("candidate_companies", []),
        str(entry.get("request_mode") or request.mode),
        str(entry.get("request_language") or request.language),
    )


def _semantic_decision(cache_type: str, score: float, conflicts: list[str]) -> str:
    if cache_type == "event_evidence":
        if score >= 0.84 and not conflicts:
            return "hard"
        if score >= 0.45:
            return "warm"
        return "miss"
    if score >= 0.96 and not conflicts:
        return "hard"
    if score >= 0.60:
        return "warm"
    return "miss"


def _decision_application(cache_type: str, decision: str, semantic_reuse: bool) -> str:
    contract = CACHE_REUSE_CONTRACTS[cache_type]
    if cache_type != "event_evidence":
        return "exact_only" if decision == "hard" else "recompute"
    if not semantic_reuse:
        return "disabled" if decision in {"hard", "warm"} else "recompute"
    if decision == "hard" and contract["semantic_hard"]:
        return "full_reuse"
    if decision == "warm" and contract["warm_fields"]:
        return "warm_reference"
    return "recompute"


def _decision_reason(cache_type: str, decision: str, score: float, conflicts: list[str]) -> str:
    conflict_text = f" Conflicts: {', '.join(conflicts)}." if conflicts else ""
    if decision == "hard":
        return f"The active cache is equivalent under the {cache_type} reuse policy (similarity {score:.2f})."
    if decision == "warm":
        return (
            "Related evidence can be reused, but the judgment should be recomputed "
            f"(similarity {score:.2f}).{conflict_text}"
        )
    return f"Similarity is below the safe reuse threshold (similarity {score:.2f}).{conflict_text}"


def _reusable_parts(cache_type: str, decision: str) -> list[str]:
    if decision == "miss":
        return []
    if cache_type in _FACT_CACHE_TYPES:
        return ["facts", "evidence", "known constraints"]
    if decision == "warm":
        return ["prior facts", "candidate actors", "prior assumptions"]
    return ["structured output"]


def _recompute_parts(cache_type: str) -> list[str]:
    if cache_type in _FACT_CACHE_TYPES:
        return ["context research"]
    if cache_type == "event_judgment":
        return ["pressure points", "likely constraints", "unknowns"]
    if cache_type in {"final_simulation", "multi_company_comparison"}:
        return ["strategic judgment", "confidence", "unknowns"]
    if cache_type == "interaction_graph":
        return ["nodes", "edges", "bottlenecks"]
    if cache_type == "round_simulation":
        return ["actions", "reactions", "market effects"]
    return ["scenario assumptions", "outcomes", "watch items"]


def _extract_matches(text: str, groups: dict[str, tuple[str, ...]]) -> set[str]:
    return {
        name
        for name, terms in groups.items()
        if any(term in text for term in terms)
    }


def _extract_concepts(text: str) -> set[str]:
    concepts = _extract_matches(text, _CONCEPT_TERMS)
    has_demand = "demand" in text or "수요" in text
    if has_demand and any(term in text for term in ("strong", "growth", "surge", "boom", "강세", "증가", "급증")):
        concepts.add("demand_growth")
    if has_demand and any(term in text for term in ("weak", "decline", "drop", "slowdown", "약세", "감소", "둔화")):
        concepts.add("demand_decline")
    return concepts


def _extract_entities(
    original: str,
    normalized: str,
    concepts: list[str],
    directions: list[str],
) -> set[str]:
    tokens = set(re.findall(r"[0-9a-z][0-9a-z.+-]{1,}|[가-힣]{2,}", normalized))
    upper_tokens = {token.casefold() for token in re.findall(r"\b[A-Z][A-Z0-9.+-]{1,}\b", original)}
    excluded = set(_STOPWORDS)
    for terms in (*_CONCEPT_TERMS.values(), *_DIRECTION_TERMS.values(), *_TIME_TERMS.values()):
        for term in terms:
            excluded.update(normalize_event_text(term).split())
    entities = {token.strip(".+-") for token in tokens if token not in excluded and len(token.strip(".+-")) > 1}
    entities.update(upper_tokens)
    entities.difference_update(concepts)
    entities.difference_update(directions)
    return entities


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set and not right_set:
        return 1.0
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def _optional_jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set and not right_set:
        return 1.0
    return _jaccard(left_set, right_set)


def _has_opposite(left: Iterable[str], right: Iterable[str], first: str, second: str) -> bool:
    left_set, right_set = set(left), set(right)
    return (first in left_set and second in right_set) or (second in left_set and first in right_set)
