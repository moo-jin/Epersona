from __future__ import annotations

import os
import threading
from typing import Any, Callable

from app.core.schemas import (
    InteractionGraph,
    MultiCompanyComparison,
    RoundAction,
    RoundSimulation,
    ScenarioBranches,
    SimulationRound,
)
from app.services.openai_client import OpenAIClient


class ComparisonSynthesizer:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()
        # Multi-agent round settings: each actor is a separate LLM call per round,
        # reacting only to publicly observable behavior from earlier rounds.
        self.round_count = max(1, int(os.getenv("ROUND_SIM_ROUNDS", "5")))
        self.max_round_actors = max(2, int(os.getenv("ROUND_SIM_MAX_ACTORS", "10")))
        self.multi_agent_rounds = os.getenv("ROUND_SIM_MULTI_AGENT", "1").strip().lower() not in {"0", "false", "no"}

    def compare(
        self,
        event: str,
        company_payloads: list[dict],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MultiCompanyComparison:
        return self.openai_client.generate_multi_company_comparison(
            event=event,
            company_payloads=company_payloads,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def build_interaction_graph(
        self,
        event: str,
        company_payloads: list[dict],
        comparison: MultiCompanyComparison,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> InteractionGraph:
        return self.openai_client.generate_interaction_graph(
            event=event,
            company_payloads=company_payloads,
            comparison=comparison,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def simulate_rounds(
        self,
        event: str,
        company_payloads: list[dict],
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        selected_companies: list[str] | None = None,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundSimulation:
        if not self.multi_agent_rounds:
            # Legacy mode: one LLM call narrates every actor's rounds at once.
            return self.openai_client.generate_round_simulation(
                event=event,
                company_payloads=company_payloads,
                comparison=comparison,
                interaction_graph=interaction_graph,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
        return self._simulate_rounds_multi_agent(
            event=event,
            company_payloads=company_payloads,
            comparison=comparison,
            interaction_graph=interaction_graph,
            selected_companies=selected_companies or [],
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def _simulate_rounds_multi_agent(
        self,
        event: str,
        company_payloads: list[dict],
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        selected_companies: list[str],
        mode: str,
        language: str,
        monitor_callback: Callable[[str], None] | None,
        stream_api_output: bool,
        cancel_event: threading.Event | None,
    ) -> RoundSimulation:
        def emit(message: str) -> None:
            if monitor_callback:
                monitor_callback(message)

        actors = [
            (self._actor_name(payload), self._actor_briefing(payload))
            for payload in company_payloads
        ]
        if len(actors) > self.max_round_actors:
            dropped = [name for name, _ in actors[self.max_round_actors :]]
            emit(f"[rounds] Actor cap {self.max_round_actors} reached; excluded from rounds: {', '.join(dropped)}\n")
            actors = actors[: self.max_round_actors]

        graph_nodes = [
            {
                "id": node.id,
                "label": node.label,
                "type": node.node_type,
                "stage": node.value_chain_stage,
                "stage_detail": node.stage_detail,
            }
            for node in interaction_graph.nodes
        ]

        emit(
            f"[rounds] Multi-agent simulation: {len(actors)} actors x {self.round_count} rounds "
            f"(+shock +referees +final = ~{self.round_count * (len(actors) + 1) + 2} calls).\n"
        )

        # Round 0: initial shock before any actor responds.
        shock = self.openai_client.generate_round_shock_assessment(
            event=event,
            comparison=comparison,
            interaction_graph=interaction_graph,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        rounds: list[SimulationRound] = [
            SimulationRound(
                round_number=0,
                title=shock.title,
                actions=[],
                market_effects=shock.market_effects,
                updated_bottlenecks=shock.updated_bottlenecks,
            )
        ]
        observable_history: list[dict[str, Any]] = [
            {
                "round": 0,
                "title": shock.title,
                "actor_moves": [],
                "market_effects": [effect.description for effect in shock.market_effects],
                "bottlenecks": shock.updated_bottlenecks,
            }
        ]

        # Each actor privately remembers its own past moves and reasoning; that memory
        # is never shown to other actors.
        private_memory: dict[str, list[dict[str, Any]]] = {}

        for round_number in range(1, self.round_count + 1):
            emit(f"\n[rounds] === Round {round_number}: collecting actor moves ===\n")
            round_actions: list[RoundAction] = []
            public_moves: list[dict[str, Any]] = []
            for actor_name, briefing in actors:
                try:
                    move = self.openai_client.generate_agent_round_move(
                        actor=actor_name,
                        actor_briefing=briefing,
                        event=event,
                        round_number=round_number,
                        observable_history=observable_history,
                        graph_nodes=graph_nodes,
                        your_previous_moves=private_memory.get(actor_name, []),
                        mode=mode,
                        language=language,
                        monitor_callback=monitor_callback,
                        stream_api_output=stream_api_output,
                        cancel_event=cancel_event,
                    )
                except Exception as exc:  # keep the round alive if one actor call fails
                    if cancel_event and cancel_event.is_set():
                        raise
                    emit(f"[rounds] {actor_name} move failed this round, skipping: {exc}\n")
                    continue
                round_actions.append(
                    RoundAction(
                        actor=actor_name,
                        action=move.action,
                        rationale=move.rationale,
                        affects=move.affects,
                        public_signal=move.public_signal,
                        internal_moves=move.internal_moves,
                    )
                )
                private_memory.setdefault(actor_name, []).append(
                    {
                        "round": round_number,
                        "action": move.action,
                        "private_rationale": move.rationale,
                        "internal_moves": move.internal_moves,
                    }
                )
                # Only observable information propagates to other actors: no rationale,
                # no internal decisions.
                public_moves.append(
                    {
                        "actor": actor_name,
                        "action": move.action,
                        "public_signal": move.public_signal,
                        "affects": move.affects,
                    }
                )
            if not round_actions:
                raise RuntimeError(f"All actor moves failed in round {round_number}.")

            assessment = self.openai_client.generate_round_market_assessment(
                event=event,
                round_number=round_number,
                round_moves=public_moves,
                observable_history=observable_history,
                graph_nodes=graph_nodes,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            rounds.append(
                SimulationRound(
                    round_number=round_number,
                    title=assessment.title,
                    actions=round_actions,
                    market_effects=assessment.market_effects,
                    updated_bottlenecks=assessment.updated_bottlenecks,
                )
            )
            observable_history.append(
                {
                    "round": round_number,
                    "title": assessment.title,
                    "actor_moves": public_moves,
                    "market_effects": [effect.description for effect in assessment.market_effects],
                    "bottlenecks": assessment.updated_bottlenecks,
                }
            )

        selected_keys = {name.casefold() for name in selected_companies}
        actor_list = [
            {
                "name": actor_name,
                "is_selected_company": actor_name.casefold() in selected_keys,
                "kind": "sector_cluster" if "consensus" in actor_name.casefold() else "company",
            }
            for actor_name, _ in actors
        ]
        final = self.openai_client.generate_round_final_synthesis(
            event=event,
            rounds_record=observable_history,
            actors=actor_list,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        return RoundSimulation(
            event_summary=comparison.event_summary,
            rounds=rounds,
            headline=final.headline,
            actor_outlooks=final.actor_outlooks,
            final_market_state=final.final_market_state,
            winners=final.winners,
            losers_or_pressured_parties=final.losers_or_pressured_parties,
            watch_items=final.watch_items,
            unknowns=final.unknowns,
            confidence=final.confidence,
        )

    @staticmethod
    def _actor_name(payload: dict) -> str:
        return (
            payload.get("company")
            or payload.get("context_bundle", {}).get("company_name")
            or "Unknown actor"
        )

    @staticmethod
    def _actor_briefing(payload: dict) -> dict[str, Any]:
        simulation = payload.get("simulation") or {}
        bundle = payload.get("context_bundle") or {}
        profile = bundle.get("company_profile") or {}
        return {
            "business_model": profile.get("business_model", ""),
            "revenue_drivers": (profile.get("revenue_drivers") or [])[:5],
            "major_customers": (profile.get("major_customers") or [])[:5],
            "supply_chain_dependencies": (profile.get("supply_chain_dependencies") or [])[:5],
            "strategic_priorities": (profile.get("strategic_priorities") or [])[:5],
            "financial_signals": (profile.get("financial_signals") or [])[:5],
            "your_risks": (profile.get("risks") or [])[:5],
            "market_position": profile.get("market_position"),
            "market_share_estimate": profile.get("market_share_estimate", ""),
            "pricing_power": profile.get("pricing_power"),
            "supply_chain_leverage": profile.get("supply_chain_leverage", ""),
            "core_assumption": simulation.get("core_assumption", ""),
            "pressure_points": [
                {"name": item.get("name", ""), "severity": item.get("severity", ""), "reason": item.get("reason", "")}
                for item in simulation.get("pressure_points", [])
            ][:5],
            "planned_immediate_response": [item.get("action", "") for item in simulation.get("immediate_response", [])][:4],
            "planned_medium_term": [item.get("action", "") for item in simulation.get("medium_term_strategy", [])][:3],
            "tradeoffs_you_face": (simulation.get("tradeoffs") or [])[:4],
            "your_planned_public_message": simulation.get("likely_public_message", ""),
            "agreement_level": simulation.get("agreement_level"),
            "dissenting_views": (simulation.get("dissenting_views") or [])[:3],
        }

    def branch_scenarios(
        self,
        event: str,
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        round_simulation: RoundSimulation,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> ScenarioBranches:
        return self.openai_client.generate_scenario_branches(
            event=event,
            comparison=comparison,
            interaction_graph=interaction_graph,
            round_simulation=round_simulation,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
