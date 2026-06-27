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


class SimulationRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context_bundle: ContextBundle
    prompt_bundle: PromptBundle
    simulation: SimulationResponse
    markdown_report: str
    cache_hit: bool = False


class MultiCompanyRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_results: list[SimulationRunResult]
    comparison: MultiCompanyComparison
    comparison_markdown: str
    cache_hit: bool = False
