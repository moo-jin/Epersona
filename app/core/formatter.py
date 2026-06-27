from __future__ import annotations

from app.core.schemas import (
    ContextBundle,
    EvidenceItem,
    MultiCompanyComparison,
    PressurePoint,
    SimulationResponse,
    StrategicAction,
)


def _bullet_list(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- None provided"


def _pressure_points(items: list[PressurePoint]) -> str:
    rows = ["| Name | Severity | Reason |", "| --- | --- | --- |"]
    rows.extend(f"| {item.name} | {item.severity} | {item.reason} |" for item in items)
    return "\n".join(rows)


def _actions(items: list[StrategicAction]) -> str:
    sections: list[str] = []
    for index, item in enumerate(items, start=1):
        sections.append(
            "\n".join(
                [
                    f"### {index}. {item.action}",
                    f"- Rationale: {item.rationale}",
                    f"- Expected effect: {item.expected_effect}",
                    f"- Risk: {item.risk}",
                    f"- Confidence: {item.confidence:.2f}",
                ]
            )
        )
    return "\n\n".join(sections)


def _evidence(items: list[EvidenceItem]) -> str:
    if not items:
        return "- No evidence items were returned."

    rows = ["| Claim | Source | Relevance |", "| --- | --- | --- |"]
    for item in items:
        source = f"[{item.source_title}]({item.source_url})"
        rows.append(f"| {item.claim} | {source} | {item.relevance} |")
    return "\n".join(rows)


class Formatter:
    def to_markdown(self, simulation: SimulationResponse, context_bundle: ContextBundle) -> str:
        evidence_summary = context_bundle.evidence_summary
        return "\n\n".join(
            [
                "# Corporate Response Simulation Report",
                f"## 1. Company\n{simulation.company}",
                f"## 2. Event Summary\n{simulation.event_summary}",
                f"## 3. Core Assumption\n{simulation.core_assumption}",
                f"## 4. Pressure Points\n{_pressure_points(simulation.pressure_points)}",
                f"## 5. Immediate Response\n{_actions(simulation.immediate_response)}",
                f"## 6. Medium-Term Strategy\n{_actions(simulation.medium_term_strategy)}",
                f"## 7. Long-Term Strategy\n{_actions(simulation.long_term_strategy)}",
                f"## 8. Likely Public Message\n{simulation.likely_public_message}",
                f"## 9. Trade-offs\n{_bullet_list(simulation.tradeoffs)}",
                f"## 10. Second-Order Effects\n{_bullet_list(simulation.second_order_effects)}",
                f"## 11. Unknowns\n{_bullet_list(simulation.unknowns)}",
                f"## 12. Overall Confidence\n{simulation.overall_confidence:.2f}",
                "## 13. Evidence Summary\n" + _evidence(evidence_summary),
                "## 14. Context Bundle Notes\n"
                + "\n".join(
                    [
                        f"### Macro Context\n{context_bundle.macro_context.summary}",
                        "### Macro Indicators\n"
                        + _bullet_list(
                            [
                                f"{item.name}: {item.value} - {item.interpretation}"
                                for item in context_bundle.macro_context.key_indicators
                            ]
                        ),
                        f"### Behavior Framework\nScenario type: {context_bundle.behavior_framework.scenario_type}\n"
                        + _bullet_list(context_bundle.behavior_framework.principles),
                        f"### Company Profile\n{context_bundle.company_profile.business_model}",
                        "### Company Strategic Priorities\n"
                        + _bullet_list(context_bundle.company_profile.strategic_priorities),
                        f"### Event Context\n{context_bundle.event_context.event_summary}",
                        "### Event Pressure Points\n"
                        + _bullet_list(context_bundle.event_context.pressure_points),
                        f"### Context Unknowns\n{_bullet_list(context_bundle.unknowns)}",
                    ]
                ),
            ]
        )

    def comparison_to_markdown(self, comparison: MultiCompanyComparison) -> str:
        rows = [
            "| Company | Position | Advantage | Vulnerability | First Move | Bargaining Power | Confidence |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for item in comparison.companies:
            rows.append(
                "| "
                + " | ".join(
                    [
                        item.company,
                        item.strategic_position,
                        item.main_advantage,
                        item.main_vulnerability,
                        item.likely_first_move,
                        item.bargaining_power,
                        f"{item.confidence:.2f}",
                    ]
                )
                + " |"
            )

        return "\n\n".join(
            [
                "# Multi-Company Scenario Comparison",
                f"## Event Summary\n{comparison.event_summary}",
                "## Company Positions\n" + "\n".join(rows),
                "## Shared Pressure Points\n" + _bullet_list(comparison.shared_pressure_points),
                "## Divergent Incentives\n" + _bullet_list(comparison.divergent_incentives),
                "## Likely Tensions\n" + _bullet_list(comparison.likely_tensions),
                "## Potential Coalitions\n" + _bullet_list(comparison.potential_coalitions),
                "## Key Bottlenecks\n" + _bullet_list(comparison.key_bottlenecks),
                "## Unknowns\n" + _bullet_list(comparison.unknowns),
                f"## Overall Confidence\n{comparison.overall_confidence:.2f}",
            ]
        )
