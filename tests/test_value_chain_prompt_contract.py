from app.core.controller import (
    INTERACTION_GRAPH_CONTRACT_VERSION,
    ROUND_SIMULATION_CONTRACT_VERSION,
    SCENARIO_BRANCH_CONTRACT_VERSION,
)
from app.services.openai_client import INTERACTION_GRAPH_SYSTEM_INSTRUCTION


def test_value_chain_contract_versions_are_current() -> None:
    assert INTERACTION_GRAPH_CONTRACT_VERSION == "value_chain_v4"
    assert ROUND_SIMULATION_CONTRACT_VERSION == "value_chain_v7"
    assert SCENARIO_BRANCH_CONTRACT_VERSION == "value_chain_v7"


def test_interaction_graph_prompt_defines_edge_direction_semantics() -> None:
    assert "depends_on: source is the dependent actor" in INTERACTION_GRAPH_SYSTEM_INSTRUCTION
    assert "supplies_to: source provides" in INTERACTION_GRAPH_SYSTEM_INSTRUCTION
    assert "constrains: source is the bottleneck/constraint" in INTERACTION_GRAPH_SYSTEM_INSTRUCTION
    assert "selected target companies to the core stage" in INTERACTION_GRAPH_SYSTEM_INSTRUCTION
