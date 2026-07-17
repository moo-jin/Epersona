from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class BehaviorFramework(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_type: str = Field(..., min_length=1)
    principles: list[str] = Field(default_factory=list)
    typical_actions: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    failure_modes: list[str] = Field(default_factory=list)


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


class EventContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    event_summary: str = Field(..., min_length=1)
    affected_segments: list[str] = Field(default_factory=list)
    pressure_points: list[str] = Field(default_factory=list)
    likely_constraints: list[str] = Field(default_factory=list)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)

    def to_evidence(self) -> "EventEvidence":
        return EventEvidence(
            company_name=self.company_name,
            event_summary=self.event_summary,
            affected_segments=self.affected_segments,
            evidence_summary=self.evidence_summary,
        )

    def to_judgment(self) -> "EventJudgment":
        return EventJudgment(
            company_name=self.company_name,
            pressure_points=self.pressure_points,
            likely_constraints=self.likely_constraints,
            unknowns=self.unknowns,
        )

    @classmethod
    def from_parts(cls, evidence: "EventEvidence", judgment: "EventJudgment") -> "EventContext":
        if evidence.company_name.casefold() != judgment.company_name.casefold():
            raise ValueError("event evidence and judgment must refer to the same company")
        return cls(
            company_name=evidence.company_name,
            event_summary=evidence.event_summary,
            affected_segments=evidence.affected_segments,
            pressure_points=judgment.pressure_points,
            likely_constraints=judgment.likely_constraints,
            evidence_summary=evidence.evidence_summary,
            unknowns=judgment.unknowns,
        )


class EventEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    event_summary: str = Field(..., min_length=1)
    affected_segments: list[str] = Field(default_factory=list)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)


class EventJudgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    pressure_points: list[str] = Field(default_factory=list)
    likely_constraints: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)


class EventEvidenceBatch(BaseModel):
    """One shared web research pass producing per-company evidence for the same event."""

    model_config = ConfigDict(extra="forbid")

    items: list[EventEvidence] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def require_non_empty_items(cls, value: list) -> list:
        if not value:
            raise ValueError("evidence batch must contain at least one company")
        return value

    def find(self, company_name: str) -> "EventEvidence | None":
        key = company_name.strip().casefold()
        for item in self.items:
            if item.company_name.strip().casefold() == key:
                return item
        return None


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


class ScenarioSignature(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = "scenario_signature_v1"
    original_event: str = Field(..., min_length=1)
    normalized_event: str = Field(..., min_length=1)
    scenario_type: str = Field(..., min_length=1)
    concepts: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    directions: list[str] = Field(default_factory=list)
    time_horizon: str = "unspecified"
    companies: list[str] = Field(default_factory=list)
    mode: Literal["fast", "high_quality"] = "fast"
    language: Literal["default", "english"] = "default"


class CacheReuseDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cache_type: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)
    decision: Literal["hard", "warm", "miss"]
    application: Literal["full_reuse", "warm_reference", "exact_only", "recompute", "disabled"]
    similarity: float = Field(..., ge=0.0, le=1.0)
    matched_filename: str = ""
    matched_label: str = ""
    reason: str = Field(..., min_length=1)
    reusable_parts: list[str] = Field(default_factory=list)
    recompute_parts: list[str] = Field(default_factory=list)


class CacheReuseShadowReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_mode: Literal["shadow"] = "shadow"
    bypass_cache_requested: bool = False
    semantic_reuse_enabled: bool = False
    signature: ScenarioSignature
    decisions: list[CacheReuseDecision] = Field(default_factory=list)
    hard_count: int = Field(..., ge=0)
    warm_count: int = Field(..., ge=0)
    miss_count: int = Field(..., ge=0)


class CacheReuseApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cache_type: str = Field(..., min_length=1)
    target: str = Field(..., min_length=1)
    action: Literal["semantic_hard", "warm_reference"]
    source_filename: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)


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
    confidence: float = Field(..., ge=0.0, le=1.0)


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


class InteractionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    node_type: Literal["company", "customer", "supplier", "regulator", "market_segment", "resource", "other"]
    value_chain_stage: Literal["upstream", "core", "downstream", "external", "market", "resource", "other"] = "other"
    importance: Literal["low", "medium", "high"] = "medium"
    summary: str = Field(..., min_length=1)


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


class BaseValueChainEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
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
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)


class BaseValueChainGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph_scope: str = Field(..., min_length=1)
    companies: list[str] = Field(default_factory=list)
    nodes: list[InteractionNode] = Field(default_factory=list)
    edges: list[BaseValueChainEdge] = Field(default_factory=list)
    structural_bottleneck_nodes: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("companies", "nodes", "edges")
    @classmethod
    def require_non_empty_base_graph_lists(cls, value: list) -> list:
        if not value:
            raise ValueError("base value-chain graph companies, nodes, and edges must not be empty")
        return value


class GraphNodeImpact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(..., min_length=1)
    direction: Literal["positive", "negative", "mixed", "neutral"]
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str = Field(..., min_length=1)


class GraphEdgeDelta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edge_id: str = Field(..., min_length=1)
    strength_delta: int = Field(default=0, ge=-2, le=2)
    status: Literal["active", "suspended"] = "active"
    rationale: str = Field(..., min_length=1)


class EventShockOverlay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_summary: str = Field(..., min_length=1)
    companies: list[str] = Field(default_factory=list)
    base_graph_hash: str = Field(..., min_length=1)
    node_impacts: list[GraphNodeImpact] = Field(default_factory=list)
    edge_deltas: list[GraphEdgeDelta] = Field(default_factory=list)
    added_nodes: list[InteractionNode] = Field(default_factory=list)
    added_edges: list[BaseValueChainEdge] = Field(default_factory=list)
    shock_bottleneck_nodes: list[str] = Field(default_factory=list)
    leverage_shifts: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    @field_validator("companies")
    @classmethod
    def require_overlay_companies(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("event shock overlay companies must not be empty")
        return value


class LayeredGraphArtifacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_graph: BaseValueChainGraph
    event_overlay: EventShockOverlay
    resolved_graph: InteractionGraph


class RoundAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    affects: list[str] = Field(default_factory=list)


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


class RoundSimulation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_summary: str = Field(..., min_length=1)
    rounds: list[SimulationRound] = Field(default_factory=list)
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
    reuse_shadow_report: CacheReuseShadowReport | None = None
    reuse_applications: list[CacheReuseApplication] = Field(default_factory=list)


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
    reuse_shadow_report: CacheReuseShadowReport | None = None
    reuse_applications: list[CacheReuseApplication] = Field(default_factory=list)
