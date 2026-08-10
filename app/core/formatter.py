from __future__ import annotations

from app.core.schemas import (
    ContextBundle,
    EvidenceItem,
    EvidenceQualityReport,
    InteractionGraph,
    MultiCompanyComparison,
    PressurePoint,
    RoundSimulation,
    ScenarioBranches,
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
                    f"- Confidence: {item.confidence:.2f}" if item.confidence is not None else "- Confidence: n/a",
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
        consensus_sections: list[str] = []
        if simulation.agreement_level is not None:
            consensus_sections.append(
                f"## Cluster Consensus\n- Agreement level: {simulation.agreement_level}"
            )
            consensus_sections.append(
                "### Dissenting Views\n" + _bullet_list(simulation.dissenting_views)
            )
        return "\n\n".join(
            [
                "# Corporate Response Simulation Report",
                *(
                    [f"## Executive Answer\n{simulation.executive_answer}"]
                    if simulation.executive_answer
                    else []
                ),
                f"## 1. Company\n{simulation.company}",
                *consensus_sections,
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
                        "### Market Position\n"
                        + _bullet_list(
                            [
                                item
                                for item in [
                                    f"Position: {context_bundle.company_profile.market_position}"
                                    if context_bundle.company_profile.market_position
                                    else "",
                                    f"Share: {context_bundle.company_profile.market_share_estimate}"
                                    if context_bundle.company_profile.market_share_estimate
                                    else "",
                                    f"Pricing power: {context_bundle.company_profile.pricing_power}"
                                    if context_bundle.company_profile.pricing_power
                                    else "",
                                    f"Supply-chain leverage: {context_bundle.company_profile.supply_chain_leverage}"
                                    if context_bundle.company_profile.supply_chain_leverage
                                    else "",
                                ]
                                if item
                            ]
                        ),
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
                *(
                    [f"## Executive Answer\n{comparison.executive_answer}"]
                    if comparison.executive_answer
                    else []
                ),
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

    def interaction_graph_to_markdown(self, graph: InteractionGraph) -> str:
        node_rows = [
            "| ID | Label | Type | Stage | Stage Detail | Importance | Summary |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        node_rows.extend(
            f"| {node.id} | {node.label} | {node.node_type} | {node.value_chain_stage} | {node.stage_detail or '-'} | {node.importance} | {node.summary} |"
            for node in graph.nodes
        )
        edge_rows = [
            "| Source | Relationship | Target | Strength | Value Flow | Rationale |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        edge_rows.extend(
            f"| {edge.source} | {edge.relationship} | {edge.target} | {edge.strength} | {edge.value_flow} | {edge.rationale} |"
            for edge in graph.edges
        )
        return "\n\n".join(
            [
                "# Interaction Graph",
                f"## Event Summary\n{graph.event_summary}",
                "## Nodes\n" + "\n".join(node_rows),
                "## Edges\n" + "\n".join(edge_rows),
                "## Bottleneck Nodes\n" + _bullet_list(graph.bottleneck_nodes),
                "## Leverage Shifts\n" + _bullet_list(graph.leverage_shifts),
                "## Unknowns\n" + _bullet_list(graph.unknowns),
                f"## Confidence\n{graph.confidence:.2f}",
            ]
        )

    _OUTLOOK_ARROWS = {
        "strong_up": "▲▲ Strong Up",
        "up": "▲ Up",
        "neutral": "→ Neutral",
        "down": "▼ Down",
        "strong_down": "▼▼ Strong Down",
    }
    _OUTLOOK_ARROWS_KO = {
        "strong_up": "▲▲ 강한 상승",
        "up": "▲ 상승",
        "neutral": "→ 중립",
        "down": "▼ 하락",
        "strong_down": "▼▼ 강한 하락",
    }
    _CONVICTION_KO = {"low": "낮음", "medium": "보통", "high": "높음"}

    def round_simulation_to_markdown(self, simulation: RoundSimulation, language: str = "default") -> str:
        arrows = self._OUTLOOK_ARROWS if language == "english" else self._OUTLOOK_ARROWS_KO
        conviction_labels = {} if language == "english" else self._CONVICTION_KO
        sections = ["# Round-Based Market Simulation"]
        if simulation.headline:
            sections.append(f"## Verdict\n**{simulation.headline}**")
        if simulation.actor_outlooks:
            outlook_rows = [
                "| Actor | Outlook | Conviction | Horizon | Why |",
                "| --- | --- | --- | --- | --- |",
            ]
            for outlook in simulation.actor_outlooks:
                actor_label = f"**{outlook.actor}** (selected)" if outlook.is_selected_company else outlook.actor
                outlook_rows.append(
                    f"| {actor_label} | {arrows.get(outlook.direction, outlook.direction)} "
                    f"| {conviction_labels.get(outlook.conviction, outlook.conviction)} "
                    f"| {outlook.horizon or '-'} | {outlook.rationale} |"
                )
            outlook_rows.append("")
            outlook_rows.append(
                "_Scenario-conditional directional judgment from the simulation - not investment advice._"
            )
            sections.append("## Actor Outlooks\n" + "\n".join(outlook_rows))
        sections.append(f"## Event Summary\n{simulation.event_summary}")
        for round_item in simulation.rounds:
            action_lines = [
                f"- {action.actor}: {action.action} | {action.rationale}"
                + (f" | public signal: {action.public_signal}" if action.public_signal else "")
                + (f" | internal: {'; '.join(action.internal_moves)}" if action.internal_moves else "")
                + (
                    " | messages: "
                    + "; ".join(f"-> {message.to}: {message.message}" for message in action.public_messages)
                    if action.public_messages
                    else ""
                )
                for action in round_item.actions
            ]
            effect_lines = [
                f"- {effect.description} (confidence {effect.confidence:.2f})"
                for effect in round_item.market_effects
            ]
            sections.append(
                "\n".join(
                    [
                        f"## Round {round_item.round_number}: {round_item.title}",
                        "### Actions",
                        _bullet_list(action_lines),
                        "### Market Effects",
                        _bullet_list(effect_lines),
                        "### Updated Bottlenecks",
                        _bullet_list(round_item.updated_bottlenecks),
                    ]
                )
            )
        sections.extend(
            [
                f"## Final Market State\n{simulation.final_market_state}",
                "## Winners\n" + _bullet_list(simulation.winners),
                "## Pressured Parties\n" + _bullet_list(simulation.losers_or_pressured_parties),
                "## Watch Items\n" + _bullet_list(simulation.watch_items),
                "## Unknowns\n" + _bullet_list(simulation.unknowns),
                f"## Confidence\n{simulation.confidence:.2f}",
            ]
        )
        return "\n\n".join(sections)

    def scenario_branches_to_markdown(self, branches: ScenarioBranches) -> str:
        def branch_section(title: str, branch) -> str:
            return "\n".join(
                [
                    f"## {title}: {branch.name}",
                    *([f"**{branch.headline}**", ""] if branch.headline else []),
                    f"- Probability: {branch.probability}",
                    f"- Core assumption: {branch.core_assumption}",
                    "### Trigger Conditions",
                    _bullet_list(branch.trigger_conditions),
                    "### Company Impacts",
                    _bullet_list(branch.company_impacts),
                    "### Market Implications",
                    _bullet_list(branch.market_implications),
                    "### Early Indicators",
                    _bullet_list(branch.early_indicators),
                ]
            )

        return "\n\n".join(
            [
                "# Scenario Branches",
                branch_section("Base Case", branches.base_case),
                branch_section("Upside Case", branches.upside_case),
                branch_section("Downside Case", branches.downside_case),
                branch_section("Policy Or Supply Shock Case", branches.policy_or_supply_shock_case),
                "## Key Signposts\n" + _bullet_list(branches.key_signposts),
                "## Unknowns\n" + _bullet_list(branches.unknowns),
                f"## Confidence\n{branches.confidence:.2f}",
            ]
        )

    def evidence_quality_to_markdown(self, report: EvidenceQualityReport) -> str:
        return "\n\n".join(
            [
                "# Data Quality",
                f"## Quality Score\n{report.quality_score:.2f}",
                "## Evidence Counts\n"
                + "\n".join(
                    [
                        f"- Sources: {report.source_count}",
                        f"- High relevance: {report.high_relevance_count}",
                        f"- Medium relevance: {report.medium_relevance_count}",
                        f"- Low relevance: {report.low_relevance_count}",
                        f"- Missing URLs: {report.missing_url_count}",
                        f"- Duplicate source URLs: {report.duplicate_source_count}",
                        f"- Unknowns: {report.unknown_count}",
                    ]
                ),
                "## Warnings\n" + _bullet_list(report.warnings),
                "## Recommendations\n" + _bullet_list(report.recommendations),
            ]
        )
