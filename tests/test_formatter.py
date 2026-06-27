from app.core.formatter import Formatter
from app.core.schemas import (
    BehaviorFramework,
    CompanyProfile,
    ContextBundle,
    EvidenceItem,
    EventContext,
    Indicator,
    MacroContext,
    CompanyComparisonItem,
    MultiCompanyComparison,
    PressurePoint,
    PromptBundle,
    SimulationResponse,
    StrategicAction,
)


def sample_prompt_bundle() -> PromptBundle:
    return PromptBundle.from_context_bundle(sample_context_bundle())


def sample_context_bundle() -> ContextBundle:
    evidence = EvidenceItem(
        claim="HBM supply can constrain AI accelerator shipments.",
        source_title="Example Source",
        source_url="https://example.com",
        relevance="high",
    )
    return ContextBundle(
        company_name="NVIDIA",
        event="HBM shortage",
        macro_context=MacroContext(
            scope="global corporate and technology markets",
            summary="AI accelerator demand remains elevated.",
            key_indicators=[
                Indicator(
                    name="AI capex",
                    value="elevated",
                    interpretation="Cloud providers continue to invest in accelerators.",
                    source_title="Example Source",
                    source_url="https://example.com",
                )
            ],
            market_trends=["AI infrastructure demand is strong."],
            risks=["Supply-chain bottlenecks."],
            unknowns=["Forward capex plans are uncertain."],
        ),
        behavior_framework=BehaviorFramework(
            scenario_type="supply constraint",
            principles=["Prioritize scarce supply toward strategic customers."],
            typical_actions=["Allocation management", "Supplier coordination"],
            tradeoffs=["Allocation efficiency versus customer breadth."],
            failure_modes=["Overcommitting supply."],
        ),
        company_profile=CompanyProfile(
            company_name="NVIDIA",
            business_model="Fabless GPU designer dependent on advanced memory partners.",
            revenue_drivers=["Data center accelerators."],
            major_products=["AI GPUs."],
            major_customers=["Cloud providers."],
            supply_chain_dependencies=["HBM suppliers.", "Advanced foundry capacity."],
            financial_signals=["Data center revenue is a key signal."],
            strategic_priorities=["Protect strategic customer deployments."],
            risks=["Memory bottlenecks."],
            evidence_summary=[evidence],
            unknowns=["Supplier allocation terms are not public."],
        ),
        event_context=EventContext(
            company_name="NVIDIA",
            event_summary="HBM shortage worsens while AI GPU demand remains strong.",
            affected_segments=["Data center GPUs."],
            pressure_points=["HBM allocation."],
            likely_constraints=["Supplier capacity."],
            evidence_summary=[],
            unknowns=["Exact inventories."],
        ),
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


def sample_comparison() -> MultiCompanyComparison:
    return MultiCompanyComparison(
        event_summary="HBM shortage affects AI accelerator supply chains.",
        companies=[
            CompanyComparisonItem(
                company="NVIDIA",
                strategic_position="Demand owner constrained by supply.",
                main_advantage="Strong customer demand.",
                main_vulnerability="HBM and packaging bottlenecks.",
                likely_first_move="Prioritize strategic customer allocation.",
                dependency_on_others=["SK hynix", "TSMC"],
                bargaining_power="medium",
                confidence=0.72,
            ),
            CompanyComparisonItem(
                company="SK hynix",
                strategic_position="Critical memory supplier with improved leverage.",
                main_advantage="HBM supply relevance.",
                main_vulnerability="Capacity expansion execution.",
                likely_first_move="Negotiate long-term supply commitments.",
                dependency_on_others=["NVIDIA demand", "equipment suppliers"],
                bargaining_power="high",
                confidence=0.70,
            ),
        ],
        shared_pressure_points=["Advanced memory capacity."],
        divergent_incentives=["NVIDIA wants supply certainty while suppliers seek pricing power."],
        likely_tensions=["Allocation terms and pricing."],
        potential_coalitions=["Long-term supply agreements."],
        key_bottlenecks=["HBM capacity", "advanced packaging"],
        unknowns=["Exact allocation terms."],
        overall_confidence=0.71,
    )


def test_formatter_includes_core_sections_and_evidence() -> None:
    markdown = Formatter().to_markdown(sample_simulation(), sample_context_bundle())

    assert "# Corporate Response Simulation Report" in markdown
    assert "## 5. Immediate Response" in markdown
    assert "HBM supply can constrain AI accelerator shipments." in markdown
    assert "Context Bundle Notes" in markdown
    assert "Overall Confidence" in markdown


def test_formatter_renders_multi_company_comparison() -> None:
    markdown = Formatter().comparison_to_markdown(sample_comparison())

    assert "# Multi-Company Scenario Comparison" in markdown
    assert "NVIDIA" in markdown
    assert "SK hynix" in markdown
    assert "Key Bottlenecks" in markdown
