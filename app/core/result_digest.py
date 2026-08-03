"""Compact "state of this world" digest for the Q&A panel.

A finished run is ~95k tokens, two thirds of it per-company research bundles.
Sending that per question would cost more than the run itself, so the chat gets
a curated narrative digest instead: who the actors are, what each did in each
round, what shifted, and how it ended. Heavy source material (evidence,
profiles, full rationales) stays out and is looked up only on demand.

Everything here is read-only formatting of an existing result payload.
"""
from __future__ import annotations

from typing import Any

DIRECTION_LABELS = {
    "strong_up": "강한 상승",
    "up": "상승",
    "neutral": "중립",
    "down": "하락",
    "strong_down": "강한 하락",
}
BRANCH_LABELS = {
    "base_case": "기준 경로",
    "upside_case": "긍정 전개",
    "downside_case": "부정 전개",
    "policy_or_supply_shock_case": "외부 충격",
}


def _clip(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _lines(items: Any, limit: int, count: int) -> list[str]:
    return [_clip(item, limit) for item in (items or [])[:count] if str(item).strip()]


def _actor_section(payload: dict[str, Any]) -> list[str]:
    rounds = payload.get("round_simulation") or {}
    comparison = payload.get("comparison") or {}
    by_company = {
        str(item.get("company", "")): item for item in (comparison.get("companies") or [])
    }
    out: list[str] = []
    for outlook in (rounds.get("actor_outlooks") or [])[:12]:
        actor = str(outlook.get("actor", ""))
        direction = DIRECTION_LABELS.get(str(outlook.get("direction", "")), str(outlook.get("direction", "")))
        bits = [f"- {actor}: 전망 {direction}"]
        if outlook.get("conviction"):
            bits.append(f"확신 {outlook['conviction']}")
        if outlook.get("horizon"):
            bits.append(str(outlook["horizon"]))
        head = " · ".join(bits)
        detail = _clip(outlook.get("rationale"), 160)
        entry = by_company.get(actor) or {}
        extras = []
        if entry.get("main_advantage"):
            extras.append(f"강점: {_clip(entry['main_advantage'], 90)}")
        if entry.get("main_vulnerability"):
            extras.append(f"약점: {_clip(entry['main_vulnerability'], 90)}")
        if entry.get("bargaining_power"):
            extras.append(f"협상력 {entry['bargaining_power']}")
        out.append(head + (f"\n  {detail}" if detail else ""))
        if extras:
            out.append("  " + " | ".join(extras))
    return out


def _round_section(payload: dict[str, Any]) -> list[str]:
    rounds = (payload.get("round_simulation") or {}).get("rounds") or []
    out: list[str] = []
    for item in rounds:
        number = item.get("round_number", "?")
        out.append(f"[라운드 {number}] {_clip(item.get('title'), 90)}")
        for action in (item.get("actions") or [])[:10]:
            actor = str(action.get("actor", ""))
            out.append(f"  · {actor}: {_clip(action.get('action'), 170)}")
            for message in (action.get("public_messages") or [])[:2]:
                out.append(
                    f"    ✉ → {_clip(message.get('to'), 40)}: {_clip(message.get('message'), 110)}"
                )
        effects = _lines(
            [effect.get("description") for effect in (item.get("market_effects") or [])], 130, 3
        )
        if effects:
            out.append("  시장 효과: " + " / ".join(effects))
        bottlenecks = _lines(item.get("updated_bottlenecks"), 60, 4)
        if bottlenecks:
            out.append("  병목: " + ", ".join(bottlenecks))
    return out


def _graph_section(payload: dict[str, Any]) -> list[str]:
    graph = payload.get("interaction_graph") or {}
    out: list[str] = []
    nodes = graph.get("nodes") or []
    if nodes:
        grouped: dict[str, list[str]] = {}
        for node in nodes[:40]:
            grouped.setdefault(str(node.get("node_type", "other")), []).append(
                str(node.get("label") or node.get("id", ""))
            )
        for node_type, labels in grouped.items():
            out.append(f"- {node_type}: {', '.join(labels[:12])}")
    bottlenecks = _lines(graph.get("bottleneck_nodes"), 60, 6)
    if bottlenecks:
        out.append("병목 노드: " + ", ".join(bottlenecks))
    shifts = _lines(graph.get("leverage_shifts"), 130, 4)
    if shifts:
        out.append("협상력 이동: " + " / ".join(shifts))
    return out


def _scenario_section(payload: dict[str, Any]) -> list[str]:
    branches = payload.get("scenario_branches") or {}
    out: list[str] = []
    for key, label in BRANCH_LABELS.items():
        branch = branches.get(key)
        if not isinstance(branch, dict):
            continue
        head = _clip(branch.get("headline") or branch.get("name"), 120)
        probability = branch.get("probability") or "-"
        out.append(f"- {label} (확률 {probability}): {head}")
        triggers = _lines(branch.get("trigger_conditions"), 90, 2)
        if triggers:
            out.append("    발동: " + " / ".join(triggers))
    signposts = _lines(branches.get("key_signposts"), 90, 4)
    if signposts:
        out.append("관찰 신호: " + " / ".join(signposts))
    return out


def build_result_digest(payload: dict[str, Any]) -> str:
    """Render a run into the narrative context the Q&A model reasons over."""
    if not isinstance(payload, dict):
        return ""
    rounds = payload.get("round_simulation") or {}
    comparison = payload.get("comparison") or {}
    simulation = payload.get("simulation") or {}

    sections: list[str] = []

    def section(title: str, body: list[str]) -> None:
        cleaned = [line for line in body if str(line).strip()]
        if cleaned:
            sections.append(f"## {title}\n" + "\n".join(cleaned))

    event = (
        rounds.get("event_summary")
        or comparison.get("event_summary")
        or simulation.get("event_summary")
        or ""
    )
    answer = comparison.get("executive_answer") or simulation.get("executive_answer") or ""
    headline = rounds.get("headline") or ""
    section("사건", [_clip(event, 600)])
    section("결론", [_clip(headline, 300), _clip(answer, 900)])

    section("액터별 전망", _actor_section(payload))
    section("라운드 전개", _round_section(payload))
    section("가치사슬 구조", _graph_section(payload))

    closing: list[str] = []
    if rounds.get("final_market_state"):
        closing.append("최종 시장 상태: " + _clip(rounds["final_market_state"], 700))
    winners = _lines(rounds.get("winners"), 60, 6)
    if winners:
        closing.append("유리: " + ", ".join(winners))
    pressured = _lines(rounds.get("losers_or_pressured_parties"), 60, 6)
    if pressured:
        closing.append("압박: " + ", ".join(pressured))
    section("결과", closing)

    section("시나리오 분기", _scenario_section(payload))

    unresolved = _lines(rounds.get("unknowns") or comparison.get("unknowns"), 110, 5)
    section("미확인 요소", unresolved)

    tensions = _lines(comparison.get("likely_tensions"), 110, 4)
    coalitions = _lines(comparison.get("potential_coalitions"), 110, 3)
    section("갈등·연합 가능성", tensions + coalitions)

    return "\n\n".join(sections)


def describe_focus(focus: dict[str, Any] | None) -> str:
    """One line telling the model what the user is currently looking at."""
    if not isinstance(focus, dict):
        return ""
    parts: list[str] = []
    node = str(focus.get("selected_node") or "").strip()
    if node:
        parts.append(f"'{node}' 노드를 선택한 상태")
    round_number = focus.get("round_number")
    if round_number:
        parts.append(f"라운드 {round_number}을(를) 보는 중")
    tab = str(focus.get("tab") or "").strip()
    tab_labels = {
        "interactions": "가치사슬 화면",
        "overview": "종합 대시보드",
        "rounds": "라운드 리포트",
        "scenarios": "시나리오 화면",
    }
    if tab in tab_labels:
        parts.append(tab_labels[tab])
    if not parts:
        return ""
    return (
        "사용자는 지금 " + ", ".join(parts) + "입니다. "
        "대명사('얘', '이 기업', '여기')는 이 대상을 가리킬 가능성이 높습니다."
    )
