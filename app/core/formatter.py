from __future__ import annotations

from app.core.schemas import EvidenceItem, PressurePoint, PromptBundle, SimulationResponse, StrategicAction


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
    def to_markdown(self, simulation: SimulationResponse, prompt_bundle: PromptBundle) -> str:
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
                "## 13. Evidence Summary\n" + _evidence(prompt_bundle.evidence_summary),
                "## 14. Prompt Bundle Notes\n"
                + "\n".join(
                    [
                        f"### Global Market Situation\n{prompt_bundle.global_market_situation_prompt}",
                        f"### General Corporate Behavior\n{prompt_bundle.general_company_behavior_prompt}",
                        f"### Company-Specific Persona\n{prompt_bundle.company_specific_persona_prompt}",
                        f"### Prompt Builder Unknowns\n{_bullet_list(prompt_bundle.unknowns)}",
                    ]
                ),
            ]
        )
