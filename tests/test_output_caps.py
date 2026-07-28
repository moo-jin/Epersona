from app.core.schemas import (
    EventContext,
    EvidenceItem,
    MacroContext,
    PressurePoint,
    SimulationResponse,
    StrategicAction,
)
from app.services.openai_client import (
    COMPANY_PROFILE_SYSTEM_INSTRUCTION,
    COMPARISON_SYSTEM_INSTRUCTION,
    CONSENSUS_SIMULATION_SYSTEM_INSTRUCTION,
    EVENT_CONTEXT_SYSTEM_INSTRUCTION,
    MACRO_CONTEXT_SYSTEM_INSTRUCTION,
    SIMULATION_SYSTEM_INSTRUCTION,
)


def _action(index: int) -> StrategicAction:
    return StrategicAction(
        action=f"action {index}",
        rationale="r",
        expected_effect="e",
        risk="k",
        confidence=0.5,
    )


def test_simulation_lists_are_clipped_not_rejected() -> None:
    simulation = SimulationResponse(
        company="NVIDIA",
        event_summary="s",
        core_assumption="a",
        pressure_points=[PressurePoint(name=f"p{i}", severity="low", reason="r") for i in range(8)],
        immediate_response=[_action(i) for i in range(6)],
        medium_term_strategy=[_action(i) for i in range(4)],
        long_term_strategy=[_action(i) for i in range(3)],
        likely_public_message="m",
        tradeoffs=[f"t{i}" for i in range(7)],
        second_order_effects=["x"],
        unknowns=[f"u{i}" for i in range(9)],
        overall_confidence=0.5,
        dissenting_views=[f"d{i}" for i in range(5)],
    )
    assert len(simulation.immediate_response) == 3
    assert len(simulation.medium_term_strategy) == 3
    assert len(simulation.pressure_points) == 4
    assert len(simulation.tradeoffs) == 4
    assert len(simulation.unknowns) == 4
    assert len(simulation.dissenting_views) == 3


def test_event_context_evidence_is_clipped() -> None:
    context = EventContext(
        company_name="NVIDIA",
        event_summary="s",
        affected_segments=[f"seg{i}" for i in range(9)],
        evidence_summary=[
            EvidenceItem(claim=f"c{i}", source_title="t", source_url="https://example.com", relevance="high")
            for i in range(10)
        ],
        unknowns=[f"u{i}" for i in range(6)],
    )
    assert len(context.affected_segments) == 5
    assert len(context.evidence_summary) == 6
    assert len(context.unknowns) == 4


def test_macro_lists_are_clipped() -> None:
    macro = MacroContext(
        scope="global",
        summary="s",
        market_trends=[f"t{i}" for i in range(9)],
        risks=[f"r{i}" for i in range(9)],
    )
    assert len(macro.market_trends) == 5
    assert len(macro.risks) == 5


def test_brevity_rules_present_in_prompts() -> None:
    for instruction in (
        MACRO_CONTEXT_SYSTEM_INSTRUCTION,
        COMPANY_PROFILE_SYSTEM_INSTRUCTION,
        EVENT_CONTEXT_SYSTEM_INSTRUCTION,
        SIMULATION_SYSTEM_INSTRUCTION,
        COMPARISON_SYSTEM_INSTRUCTION,
        CONSENSUS_SIMULATION_SYSTEM_INSTRUCTION,
    ):
        assert "BREVITY" in instruction


def test_compact_shared_context_drops_indicators_and_evidence() -> None:
    from app.core.schemas import BehaviorFramework, Indicator, MacroContext
    from app.services.openai_client import OpenAIClient

    macro = MacroContext(
        scope="global",
        summary="short summary",
        key_indicators=[Indicator(name="rate", value="5%", interpretation="high")],
        market_trends=["t1"],
        risks=["r1"],
        unknowns=["u1"],
    )
    behavior = BehaviorFramework(
        scenario_type="supply constraint",
        principles=["p1"],
        typical_actions=["a1"],
        tradeoffs=["t1"],
        failure_modes=["f1"],
    )
    compact = OpenAIClient._compact_shared_context(macro, behavior)
    assert compact["macro_context"] == {"summary": "short summary", "risks": ["r1"]}
    assert compact["behavior_framework"] == {"scenario_type": "supply constraint", "principles": ["p1"]}
    assert "key_indicators" not in str(compact)


def test_compact_graph_payload_keeps_only_ids_and_labels() -> None:
    from app.services.openai_client import OpenAIClient
    from tests.test_formatter import sample_interaction_graph

    graph = sample_interaction_graph()
    compact = OpenAIClient._compact_graph_payload(graph)
    assert set(compact.keys()) == {"event_summary", "nodes", "bottleneck_nodes", "leverage_shifts"}
    assert all(set(node.keys()) == {"id", "label"} for node in compact["nodes"])
    assert "rationale" not in str(compact)
