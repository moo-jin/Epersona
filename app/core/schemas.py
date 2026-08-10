from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.taxonomy import normalize_sector, normalize_stage


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1)
    source_title: str = Field(..., min_length=1)
    source_url: str = Field(..., min_length=1)
    relevance: Literal["low", "medium", "high"] = "medium"


class Indicator(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    value: str = Field(..., min_length=1)
    interpretation: str = Field(..., min_length=1)
    source_title: str = Field(default="", min_length=0)
    source_url: str = Field(default="", min_length=0)


class MacroContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1)
    key_indicators: list[Indicator] = Field(default_factory=list)
    market_trends: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)

    # Output caps clip instead of failing validation: an over-long response would otherwise
    # trigger a retry (another paid call), and every extra item here rides into downstream
    # prompts. Prompts state the same limits, so clipping rarely fires.
    @field_validator("key_indicators")
    @classmethod
    def cap_indicators(cls, value: list) -> list:
        return value[:6]

    @field_validator("market_trends", "risks", "unknowns")
    @classmethod
    def cap_macro_lists(cls, value: list) -> list:
        return value[:5]


class BehaviorFramework(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_type: str = Field(..., min_length=1)
    principles: list[str] = Field(default_factory=list)
    typical_actions: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    failure_modes: list[str] = Field(default_factory=list)

    @field_validator("principles", "typical_actions", "tradeoffs", "failure_modes")
    @classmethod
    def cap_behavior_lists(cls, value: list) -> list:
        return value[:5]


class CompanyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    business_model: str = Field(..., min_length=1)
    revenue_drivers: list[str] = Field(default_factory=list)
    major_products: list[str] = Field(default_factory=list)
    major_customers: list[str] = Field(default_factory=list)
    supply_chain_dependencies: list[str] = Field(default_factory=list)
    financial_signals: list[str] = Field(default_factory=list)
    strategic_priorities: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    # Market position block: qualitative weight signals for cluster consensus.
    market_position: Literal["leader", "challenger", "follower", "niche"] | None = None
    market_share_estimate: str = Field(
        default="",
        description="Short sentence with market definition, rough share band, and period. No invented precision.",
    )
    pricing_power: Literal["low", "medium", "high"] | None = None
    supply_chain_leverage: str = Field(
        default="",
        description="Bottleneck assets or capabilities the company controls, if any.",
    )
    # Behavioral persona: how this company actually behaves, from its public record.
    management_stance: str = Field(
        default="",
        description="One line on temperament: e.g. 'aggressive counter-cyclical investor; price leader; lobbies hard'.",
    )
    crisis_track_record: list[str] = Field(
        default_factory=list,
        description="Up to 3 one-line facts on how it behaved in past shortages/crises (with year).",
    )

    @field_validator("crisis_track_record")
    @classmethod
    def cap_crisis_track_record(cls, value: list) -> list:
        return value[:3]

    @field_validator(
        "revenue_drivers",
        "major_products",
        "major_customers",
        "supply_chain_dependencies",
        "financial_signals",
        "strategic_priorities",
        "risks",
    )
    @classmethod
    def cap_profile_lists(cls, value: list) -> list:
        return value[:5]

    @field_validator("evidence_summary")
    @classmethod
    def cap_profile_evidence(cls, value: list) -> list:
        return value[:6]

    @field_validator("unknowns")
    @classmethod
    def cap_profile_unknowns(cls, value: list) -> list:
        return value[:4]


class EventContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    event_summary: str = Field(..., min_length=1)
    affected_segments: list[str] = Field(default_factory=list)
    pressure_points: list[str] = Field(default_factory=list)
    likely_constraints: list[str] = Field(default_factory=list)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)

    @field_validator("affected_segments", "pressure_points", "likely_constraints")
    @classmethod
    def cap_event_lists(cls, value: list) -> list:
        return value[:5]

    @field_validator("evidence_summary")
    @classmethod
    def cap_event_evidence(cls, value: list) -> list:
        return value[:6]

    @field_validator("unknowns")
    @classmethod
    def cap_event_unknowns(cls, value: list) -> list:
        return value[:4]


class ContextBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    event: str = Field(..., min_length=1)
    macro_context: MacroContext
    behavior_framework: BehaviorFramework
    company_profile: CompanyProfile
    event_context: EventContext

    @property
    def evidence_summary(self) -> list[EvidenceItem]:
        return [
            *self.company_profile.evidence_summary,
            *self.event_context.evidence_summary,
        ]

    @property
    def unknowns(self) -> list[str]:
        return [
            *self.macro_context.unknowns,
            *self.company_profile.unknowns,
            *self.event_context.unknowns,
        ]


class PromptBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    global_market_situation_prompt: str = Field(..., min_length=1)
    general_company_behavior_prompt: str = Field(..., min_length=1)
    company_specific_persona_prompt: str = Field(..., min_length=1)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)

    @classmethod
    def from_context_bundle(cls, context_bundle: ContextBundle) -> "PromptBundle":
        return cls(
            company_name=context_bundle.company_name,
            global_market_situation_prompt=context_bundle.macro_context.summary,
            general_company_behavior_prompt="\n".join(
                [
                    f"Scenario type: {context_bundle.behavior_framework.scenario_type}",
                    "Principles:",
                    *[f"- {item}" for item in context_bundle.behavior_framework.principles],
                    "Typical actions:",
                    *[f"- {item}" for item in context_bundle.behavior_framework.typical_actions],
                    "Tradeoffs:",
                    *[f"- {item}" for item in context_bundle.behavior_framework.tradeoffs],
                ]
            ),
            company_specific_persona_prompt="\n".join(
                [
                    context_bundle.company_profile.business_model,
                    "Strategic priorities:",
                    *[f"- {item}" for item in context_bundle.company_profile.strategic_priorities],
                    "Event pressure points:",
                    *[f"- {item}" for item in context_bundle.event_context.pressure_points],
                ]
            ),
            evidence_summary=context_bundle.evidence_summary,
            unknowns=context_bundle.unknowns,
        )


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    event: str = Field(..., min_length=1)
    mode: Literal["fast", "high_quality"] = "fast"
    language: Literal["default", "english"] = "default"
    bypass_cache: bool = False


class PressurePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    severity: Literal["low", "medium", "high", "critical"]
    reason: str = Field(..., min_length=1)


class StrategicAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    expected_effect: str = Field(..., min_length=1)
    risk: str = Field(..., min_length=1)
    # Display-only: models routinely omit it under the brevity rules, and losing a
    # whole paid run over a decorative number is the wrong trade.
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class SimulationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str = Field(..., min_length=1)
    event_summary: str = Field(..., min_length=1)
    core_assumption: str = Field(..., min_length=1)
    pressure_points: list[PressurePoint] = Field(default_factory=list)
    immediate_response: list[StrategicAction] = Field(default_factory=list)
    medium_term_strategy: list[StrategicAction] = Field(default_factory=list)
    long_term_strategy: list[StrategicAction] = Field(default_factory=list)
    likely_public_message: str = Field(..., min_length=1)
    tradeoffs: list[str] = Field(default_factory=list)
    second_order_effects: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    # Consensus-only fields: how strongly the cluster agrees and who deviates.
    agreement_level: Literal["low", "medium", "high"] | None = None
    dissenting_views: list[str] = Field(default_factory=list)
    # Direct plain-language answer for the reader; defaulted so pre-existing caches stay valid.
    executive_answer: str = ""

    @field_validator(
        "pressure_points",
        "immediate_response",
        "medium_term_strategy",
        "long_term_strategy",
        "tradeoffs",
        "second_order_effects",
        "unknowns",
    )
    @classmethod
    def require_non_empty_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("simulation output lists must not be empty")
        return value

    @field_validator("immediate_response", "medium_term_strategy", "long_term_strategy")
    @classmethod
    def cap_strategy_actions(cls, value: list) -> list:
        return value[:3]

    @field_validator("pressure_points", "tradeoffs", "second_order_effects", "unknowns")
    @classmethod
    def cap_simulation_lists(cls, value: list) -> list:
        return value[:4]

    @field_validator("dissenting_views")
    @classmethod
    def cap_dissenting_views(cls, value: list) -> list:
        return value[:3]


class CompanyComparisonItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str = Field(..., min_length=1)
    strategic_position: str = Field(..., min_length=1)
    main_advantage: str = Field(..., min_length=1)
    main_vulnerability: str = Field(..., min_length=1)
    likely_first_move: str = Field(..., min_length=1)
    dependency_on_others: list[str] = Field(default_factory=list)
    bargaining_power: Literal["low", "medium", "high"]
    confidence: float = Field(..., ge=0.0, le=1.0)


class MultiCompanyComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_summary: str = Field(..., min_length=1)
    companies: list[CompanyComparisonItem] = Field(default_factory=list)
    shared_pressure_points: list[str] = Field(default_factory=list)
    divergent_incentives: list[str] = Field(default_factory=list)
    likely_tensions: list[str] = Field(default_factory=list)
    potential_coalitions: list[str] = Field(default_factory=list)
    key_bottlenecks: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    executive_answer: str = ""

    @field_validator(
        "companies",
        "shared_pressure_points",
        "divergent_incentives",
        "likely_tensions",
        "key_bottlenecks",
        "unknowns",
    )
    @classmethod
    def require_non_empty_comparison_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("comparison output lists must not be empty")
        return value

    @field_validator(
        "shared_pressure_points",
        "divergent_incentives",
        "likely_tensions",
        "potential_coalitions",
        "key_bottlenecks",
        "unknowns",
    )
    @classmethod
    def cap_comparison_lists(cls, value: list) -> list:
        return value[:5]


class InteractionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    node_type: Literal["company", "customer", "supplier", "regulator", "market_segment", "resource", "other"]
    value_chain_stage: Literal["upstream", "core", "downstream", "external", "market", "resource", "other"] = "other"
    stage_detail: str = Field(default="", description="Sector-specific value-chain stage label, e.g. 'Foundry' or 'EDA & IP'.")
    importance: Literal["low", "medium", "high"] = "medium"
    summary: str = Field(..., min_length=1)
    sector: str = Field(default="general", min_length=1)
    members: list[str] = Field(
        default_factory=list,
        description="Representative companies behind a cluster/consensus node (filled by post-processing).",
    )
    hq_country: str = Field(
        default="",
        description="Headquarters country for company nodes (English short name, e.g. 'South Korea').",
    )

    @field_validator("label")
    @classmethod
    def cap_label_for_canvas(cls, value: str) -> str:
        # Labels paint directly onto the canvas; the prompt asks for <=18 chars and
        # this is the insurance. Parenthetical example lists get dropped first.
        trimmed = value.split("(")[0].strip() or value.strip()
        return trimmed if len(trimmed) <= 28 else trimmed[:27].rstrip() + "…"


_EDGE_RELATIONSHIPS = {
    "depends_on",
    "supplies_to",
    "competes_with",
    "pressures",
    "partners_with",
    "substitutes_for",
    "regulates",
    "constrains",
    "enables",
    "other",
}

# LLMs occasionally emit value_flow vocabulary or bare verb stems in the
# relationship field; map the common mistakes instead of failing the whole graph.
_EDGE_RELATIONSHIP_ALIASES = {
    "demand": "pressures",
    "pressure": "pressures",
    "supply": "supplies_to",
    "supplies": "supplies_to",
    "supply_to": "supplies_to",
    "materials": "supplies_to",
    "depends": "depends_on",
    "dependency": "depends_on",
    "competes": "competes_with",
    "competition": "competes_with",
    "rivalry": "competes_with",
    "partner": "partners_with",
    "partners": "partners_with",
    "partnership": "partners_with",
    "substitute": "substitutes_for",
    "substitutes": "substitutes_for",
    "substitution": "substitutes_for",
    "regulate": "regulates",
    "regulation": "regulates",
    "policy": "regulates",
    "constrain": "constrains",
    "constraint": "constrains",
    "bottleneck": "constrains",
    "capacity": "constrains",
    "enable": "enables",
    "capital": "enables",
    "invests_in": "enables",
}

_EDGE_VALUE_FLOWS = {"materials", "capacity", "demand", "capital", "policy", "information", "constraint", "other"}


class InteractionEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)
    relationship: Literal[
        "depends_on",
        "supplies_to",
        "competes_with",
        "pressures",
        "partners_with",
        "substitutes_for",
        "regulates",
        "constrains",
        "enables",
        "other",
    ]
    direction: Literal["one_way", "two_way"] = "one_way"
    strength: Literal["low", "medium", "high"]
    value_flow: Literal["materials", "capacity", "demand", "capital", "policy", "information", "constraint", "other"] = "other"
    rationale: str = Field(..., min_length=1)

    @field_validator("relationship", mode="before")
    @classmethod
    def normalize_relationship(cls, value):
        if isinstance(value, str):
            token = value.strip().lower()
            if token in _EDGE_RELATIONSHIPS:
                return token
            return _EDGE_RELATIONSHIP_ALIASES.get(token, "other")
        return value

    @field_validator("value_flow", mode="before")
    @classmethod
    def normalize_value_flow(cls, value):
        if isinstance(value, str):
            token = value.strip().lower()
            return token if token in _EDGE_VALUE_FLOWS else "other"
        return value


class InteractionGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_summary: str = Field(..., min_length=1)
    nodes: list[InteractionNode] = Field(default_factory=list)
    edges: list[InteractionEdge] = Field(default_factory=list)
    bottleneck_nodes: list[str] = Field(default_factory=list)
    leverage_shifts: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("nodes", "edges", "bottleneck_nodes", "leverage_shifts", "unknowns")
    @classmethod
    def require_non_empty_graph_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("interaction graph lists must not be empty")
        return value


class RoundAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    affects: list[str] = Field(default_factory=list)
    public_signal: str = Field(
        default="",
        description="What other market actors can actually observe of this action (announcement, price move, visible behavior).",
    )
    internal_moves: list[str] = Field(
        default_factory=list,
        description="Internal executive decisions behind the action (capex, pricing, production, hiring, guidance).",
    )
    public_messages: list[DirectedPublicMessage] = Field(
        default_factory=list,
        description="Public statements this actor addressed to specific counterparts this round.",
    )


class RoundEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(..., min_length=1)
    affected_parties: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)


class SimulationRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_number: int = Field(..., ge=0)
    title: str = Field(..., min_length=1)
    actions: list[RoundAction] = Field(default_factory=list)
    market_effects: list[RoundEffect] = Field(default_factory=list)
    updated_bottlenecks: list[str] = Field(default_factory=list)


class DirectedPublicMessage(BaseModel):
    """A public statement addressed to a specific counterpart (customer, supplier, regulator)."""

    model_config = ConfigDict(extra="forbid")

    to: str = Field(..., min_length=1, description="Exact name of the actor being addressed.")
    message: str = Field(..., min_length=1, description="The public statement (announcement, offer, warning).")


class AgentRoundMove(BaseModel):
    """One actor's decision for one round, produced by that actor's own agent call."""

    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1, description="The concrete move this actor makes this round.")
    rationale: str = Field(..., min_length=1, description="PRIVATE reasoning; never shown to other actors.")
    public_signal: str = Field(
        ...,
        min_length=1,
        description="What the market can observe of this move (announcement, price change, visible behavior).",
    )
    affects: list[str] = Field(default_factory=list, description="Interaction-graph node labels/ids this move affects.")
    internal_moves: list[str] = Field(
        default_factory=list,
        description="The internal executive decisions behind the external action: capex/budget shifts, pricing and contract terms, production/inventory planning, hiring/R&D priorities, guidance to investors.",
    )
    public_messages: list[DirectedPublicMessage] = Field(
        default_factory=list,
        description="Up to 2 NEW public statements addressed to specific counterparts — especially actors in OTHER sectors your move affects.",
    )
    replies: list[DirectedPublicMessage] = Field(
        default_factory=list,
        description="MANDATORY: one reply per message in messages_addressed_to_you (empty only if you received none).",
    )
    confidence: float = Field(..., ge=0.0, le=1.0)


class RoundMarketAssessment(BaseModel):
    """Referee output for one round: aggregate market consequences of the moves."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1)
    market_effects: list[RoundEffect] = Field(default_factory=list)
    updated_bottlenecks: list[str] = Field(default_factory=list)

    @field_validator("market_effects")
    @classmethod
    def require_effects(cls, value: list) -> list:
        if not value:
            raise ValueError("round market assessment must include at least one effect")
        return value


class ActorOutlook(BaseModel):
    """Directional outlook for one actor (company or cluster) after the simulation."""

    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=1, description="Exact actor name as provided in the actor list.")
    direction: Literal["strong_up", "up", "neutral", "down", "strong_down"]
    conviction: Literal["low", "medium", "high"]
    horizon: str = Field(default="", description="Time horizon this outlook applies to, e.g. '3-6 months'.")
    rationale: str = Field(..., min_length=1, description="One or two plain-language sentences tied to the played rounds.")
    is_selected_company: bool = False


class RoundFinalSynthesis(BaseModel):
    """Final wrap-up after all multi-agent rounds are played."""

    model_config = ConfigDict(extra="forbid")

    headline: str = Field(..., min_length=1, description="One decisive, plain-language sentence stating the bottom line.")
    final_market_state: str = Field(..., min_length=1)
    actor_outlooks: list[ActorOutlook] = Field(default_factory=list)
    winners: list[str] = Field(default_factory=list)
    losers_or_pressured_parties: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("watch_items", "unknowns", "actor_outlooks")
    @classmethod
    def require_final_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("final synthesis lists must not be empty")
        return value


class RoundSimulation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_summary: str = Field(..., min_length=1)
    rounds: list[SimulationRound] = Field(default_factory=list)
    headline: str = Field(default="", description="Decisive one-line bottom line of the simulation.")
    actor_outlooks: list[ActorOutlook] = Field(default_factory=list)
    final_market_state: str = Field(..., min_length=1)
    winners: list[str] = Field(default_factory=list)
    losers_or_pressured_parties: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("rounds", "watch_items", "unknowns")
    @classmethod
    def require_non_empty_round_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("round simulation lists must not be empty")
        return value


class ScenarioBranch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    headline: str = Field(default="", description="One plain-language sentence: what happens in this branch and who feels it.")
    probability: Literal["low", "medium", "high"]
    core_assumption: str = Field(..., min_length=1)
    trigger_conditions: list[str] = Field(default_factory=list)
    company_impacts: list[str] = Field(default_factory=list)
    market_implications: list[str] = Field(default_factory=list)
    early_indicators: list[str] = Field(default_factory=list)


class ScenarioBranches(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_case: ScenarioBranch
    upside_case: ScenarioBranch
    downside_case: ScenarioBranch
    policy_or_supply_shock_case: ScenarioBranch
    key_signposts: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)


class EvidenceQualityReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_count: int = Field(..., ge=0)
    high_relevance_count: int = Field(..., ge=0)
    medium_relevance_count: int = Field(..., ge=0)
    low_relevance_count: int = Field(..., ge=0)
    missing_url_count: int = Field(..., ge=0)
    unknown_count: int = Field(..., ge=0)
    duplicate_source_count: int = Field(..., ge=0)
    quality_score: float = Field(..., ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class SimulationRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context_bundle: ContextBundle
    prompt_bundle: PromptBundle
    simulation: SimulationResponse
    markdown_report: str
    evidence_quality: EvidenceQualityReport
    cache_hit: bool = False


class MultiCompanyRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_results: list[SimulationRunResult]
    comparison: MultiCompanyComparison
    comparison_markdown: str
    interaction_graph: InteractionGraph | None = None
    interaction_graph_markdown: str = ""
    round_simulation: RoundSimulation | None = None
    round_simulation_markdown: str = ""
    scenario_branches: ScenarioBranches | None = None
    scenario_branches_markdown: str = ""
    evidence_quality: EvidenceQualityReport
    cache_hit: bool = False


class AnalystAnswer(BaseModel):
    """One answer in the Q&A panel, grounded in a finished simulation."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(..., min_length=1, description="The answer, in the user's language.")
    citations: list[str] = Field(
        default_factory=list,
        description="Where in the simulation this came from, e.g. '라운드 3 · SK hynix'.",
    )
    followups: list[str] = Field(
        default_factory=list, description="Up to 3 short follow-up questions the user might ask next."
    )
    is_counterfactual: bool = Field(
        default=False,
        description="True when the question asks about an alternative the simulation never ran.",
    )
    counterfactual_event: str = Field(
        default="",
        description=(
            "Only when is_counterfactual: the hypothetical restated as a concrete market event "
            "(1-2 sentences, same language) ready to run as the world's next timestep."
        ),
    )

    @field_validator("citations")
    @classmethod
    def cap_citations(cls, value: list) -> list:
        return value[:4]

    @field_validator("followups")
    @classmethod
    def cap_followups(cls, value: list) -> list:
        return value[:3]


class EventMatch(BaseModel):
    """Result of comparing a new event prompt against previously simulated events."""

    model_config = ConfigDict(extra="forbid")

    match_index: int = Field(..., ge=-1, description="Index of the essentially-identical previous event, or -1 if none.")
    reason: str = Field(default="", description="One sentence on why it matches or not.")


class DiscoveredCompany(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Official company name, as commonly used in English.")
    reason: str = Field(..., min_length=1, description="Why this company is central to the event.")
    position: str = Field(default="", description="Value-chain position / sector role relative to the event.")


class CompanyDiscoveryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companies: list[DiscoveredCompany] = Field(default_factory=list)

    @field_validator("companies")
    @classmethod
    def require_companies(cls, value: list) -> list:
        if not value:
            raise ValueError("discovery must return at least one company")
        return value


class LinkedCompetitor(BaseModel):
    """A key competitor of a selected company, auto-linked into the simulation."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, description="Official company name in English.")
    competes_with: str = Field(..., min_length=1, description="The selected company this competitor primarily challenges.")
    sector: str = Field(default="general", description="Canonical sector id from the taxonomy.")
    stage: str = Field(default="other", description="Value-chain stage id valid for the sector.")
    reason: str = Field(default="", description="One sentence on why this rivalry matters for the event.")

    @model_validator(mode="after")
    def normalize_against_taxonomy(self) -> "LinkedCompetitor":
        normalized_sector = normalize_sector(self.sector)
        object.__setattr__(self, "sector", normalized_sector)
        object.__setattr__(self, "stage", normalize_stage(normalized_sector, self.stage))
        return self


class CompetitorLinkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    competitors: list[LinkedCompetitor] = Field(default_factory=list)


class EcosystemCluster(BaseModel):
    """An adjacent-sector cluster that materially feels the event (e.g. power, construction)."""

    model_config = ConfigDict(extra="forbid")

    sector: str = Field(..., min_length=1, description="Canonical sector id from the taxonomy.")
    stage: str = Field(default="other", description="Value-chain stage id valid for the sector.")
    companies: list[str] = Field(default_factory=list, description="2-4 representative real companies.")
    reason: str = Field(default="", description="Why this cluster is materially affected by the event.")

    @model_validator(mode="after")
    def normalize_against_taxonomy(self) -> "EcosystemCluster":
        normalized_sector = normalize_sector(self.sector)
        object.__setattr__(self, "sector", normalized_sector)
        object.__setattr__(self, "stage", normalize_stage(normalized_sector, self.stage))
        return self


class EcosystemClusterResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clusters: list[EcosystemCluster] = Field(default_factory=list)


class CompanyClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sector: str = Field(..., min_length=1, description="Canonical sector id from the GICS-based taxonomy.")
    industry: str = Field(default="", description="Free-text sub-industry, e.g. 'HBM memory'.")
    stage: str = Field(..., min_length=1, description="Value-chain stage id valid for the sector.")
    role: str = Field(default="", description="One short sentence on how the company participates at this position.")
    secondary: list["CompanyClassification"] = Field(
        default_factory=list,
        description="Additional value-chain positions for companies spanning multiple stages/sectors. Empty inside secondary entries.",
    )

    @model_validator(mode="after")
    def normalize_against_taxonomy(self) -> "CompanyClassification":
        normalized_sector = normalize_sector(self.sector)
        object.__setattr__(self, "sector", normalized_sector)
        object.__setattr__(self, "stage", normalize_stage(normalized_sector, self.stage))
        return self


class ClusterClassificationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    classifications: dict[str, CompanyClassification] = Field(default_factory=dict)
