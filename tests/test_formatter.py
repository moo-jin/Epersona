from app.core.formatter import Formatter
from app.core.schemas import (
    EvidenceItem,
    PressurePoint,
    PromptBundle,
    SimulationResponse,
    StrategicAction,
)


def sample_prompt_bundle() -> PromptBundle:
    return PromptBundle(
        company_name="NVIDIA",
        global_market_situation_prompt="AI accelerator demand remains elevated.",
        general_company_behavior_prompt="Prioritize strategic customers and margin discipline.",
        company_specific_persona_prompt="Fabless GPU designer dependent on advanced memory partners.",
        evidence_summary=[
            EvidenceItem(
                claim="HBM supply can constrain AI accelerator shipments.",
                source_title="Example Source",
                source_url="https://example.com",
                relevance="high",
            )
        ],
        unknowns=["Supplier allocation terms are not public."],
    )


def sample_simulation() -> SimulationResponse:
    action = StrategicAction(
        action="Prioritize allocation to strategic customers",
        rationale="Supply is constrained and demand is strong.",
        expected_effect="Protects high-value deployments.",
        risk="May frustrate smaller customers.",
        confidence=0.74,
    )
    return SimulationResponse(
        company="NVIDIA",
        event_summary="HBM shortage worsens while AI GPU demand remains strong.",
        core_assumption="Memory availability is the binding constraint.",
        pressure_points=[
            PressurePoint(
                name="HBM allocation",
                severity="high",
                reason="AI GPU shipments depend on sufficient advanced memory supply.",
            )
        ],
        immediate_response=[action],
        medium_term_strategy=[action],
        long_term_strategy=[action],
        likely_public_message="The company would emphasize customer demand and supply-chain work.",
        tradeoffs=["Allocation efficiency versus customer breadth."],
        second_order_effects=["Cloud customers may seek longer-term commitments."],
        unknowns=["Exact supplier inventories."],
        overall_confidence=0.71,
    )


def test_formatter_includes_core_sections_and_evidence() -> None:
    markdown = Formatter().to_markdown(sample_simulation(), sample_prompt_bundle())

    assert "# Corporate Response Simulation Report" in markdown
    assert "## 5. Immediate Response" in markdown
    assert "HBM supply can constrain AI accelerator shipments." in markdown
    assert "Overall Confidence" in markdown
