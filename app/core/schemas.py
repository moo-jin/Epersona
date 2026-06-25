from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str = Field(..., min_length=1)
    source_title: str = Field(..., min_length=1)
    source_url: str = Field(..., min_length=1)
    relevance: Literal["low", "medium", "high"] = "medium"


class PromptBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(..., min_length=1)
    global_market_situation_prompt: str = Field(..., min_length=1)
    general_company_behavior_prompt: str = Field(..., min_length=1)
    company_specific_persona_prompt: str = Field(..., min_length=1)
    evidence_summary: list[EvidenceItem] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)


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


class SimulationRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_bundle: PromptBundle
    simulation: SimulationResponse
    markdown_report: str
    cache_hit: bool = False
