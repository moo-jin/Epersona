from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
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
        # Actor moves within a round are informationally simultaneous, so they can run
        # concurrently — a large wall-clock win at 5 rounds x 8+ actors.
        self.parallel_rounds = os.getenv("ROUND_SIM_PARALLEL", "1").strip().lower() not in {"0", "false", "no"}
        # Keep the per-minute token burst modest: concurrent calls multiply prompt size.
        self.parallel_workers = max(1, int(os.getenv("ROUND_SIM_PARALLEL_WORKERS", "3")))
        # Rounds older than this are passed to agents in compressed form (title+effects).
        self.history_detail_rounds = max(1, int(os.getenv("ROUND_SIM_HISTORY_DETAIL", "2")))

    @staticmethod
    def _clip(text: Any, limit: int) -> str:
        value = str(text or "")
        return value if len(value) <= limit else value[: limit - 1] + "…"

    def _compress_history_for_agents(self, observable_history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Recent rounds stay detailed; older rounds shrink to title + top effects.

        This keeps each agent call's prompt small enough to avoid TPM bursts while
        preserving what actors actually react to (the newest observable behavior).
        """
        compressed: list[dict[str, Any]] = []
        cutoff = len(observable_history) - self.history_detail_rounds
        for index, entry in enumerate(observable_history):
            if index < cutoff:
                compressed.append(
                    {
                        "round": entry.get("round"),
                        "title": self._clip(entry.get("title"), 90),
                        "market_effects": [self._clip(e, 110) for e in (entry.get("market_effects") or [])[:2]],
                    }
                )
                continue
            compressed.append(
                {
                    "round": entry.get("round"),
                    "title": self._clip(entry.get("title"), 90),
                    "actor_moves": [
                        {
                            "actor": move.get("actor"),
                            "action": self._clip(move.get("action"), 220),
                            "public_signal": self._clip(move.get("public_signal"), 160),
                            "affects": (move.get("affects") or [])[:3],
                            "public_messages": [
                                {
                                    "from": m.get("from"),
                                    "to": m.get("to"),
                                    "message": self._clip(m.get("message"), 160),
                                }
                                for m in (move.get("public_messages") or [])[:2]
                            ],
                        }
                        for move in (entry.get("actor_moves") or [])
                    ],
                    "market_effects": [self._clip(e, 160) for e in (entry.get("market_effects") or [])[:3]],
                    "bottlenecks": [self._clip(b, 80) for b in (entry.get("bottlenecks") or [])[:4]],
                }
            )
        return compressed

    @staticmethod
    def _compress_briefing(briefing: dict[str, Any]) -> dict[str, Any]:
        compact: dict[str, Any] = {}
        for key, value in briefing.items():
            if isinstance(value, str):
                compact[key] = value if len(value) <= 220 else value[:219] + "…"
            elif isinstance(value, list):
                items = value[:3]
                compact[key] = [
                    item if not isinstance(item, str) or len(item) <= 140 else item[:139] + "…"
                    for item in items
                ]
            else:
                compact[key] = value
        return compact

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
        round_count: int | None = None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundSimulation:
        effective_rounds = max(1, round_count) if round_count else self.round_count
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
            effective_rounds=effective_rounds,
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
        effective_rounds: int,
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

        # Round prompts only reference nodes by label/id for `affects` targeting, and this
        # list is re-sent to every actor in every round — keep it minimal.
        graph_nodes = [
            {"id": node.id, "label": self._clip(node.label, 60)}
            for node in interaction_graph.nodes
        ]
        actors = [(name, self._compress_briefing(briefing)) for name, briefing in actors]

        emit(
            f"[rounds] Multi-agent simulation: {len(actors)} actors x {effective_rounds} rounds "
            f"(+shock +referees +final = ~{effective_rounds * (len(actors) + 1) + 2} calls).\n"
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
        # Public statements addressed to a specific actor last round, delivered to that
        # actor (and only highlighted to them) at the start of the next round.
        pending_messages: dict[str, list[dict[str, Any]]] = {}
        pending_targeted: dict[str, list[dict[str, Any]]] = {}

        def match_actor_name(raw: str) -> str | None:
            token = "".join(ch for ch in str(raw).casefold() if ch.isalnum())
            if not token:
                return None
            for actor_name, _ in actors:
                actor_token = "".join(ch for ch in actor_name.casefold() if ch.isalnum())
                if token == actor_token or token in actor_token or actor_token in token:
                    return actor_name
            return None

        for round_number in range(1, effective_rounds + 1):
            emit(f"\n[rounds] === Round {round_number}: collecting actor moves ===\n")

            compressed_history = self._compress_history_for_agents(observable_history)

            def make_move(actor_name: str, briefing: dict[str, Any], allow_stream: bool):
                return self.openai_client.generate_agent_round_move(
                    actor=actor_name,
                    actor_briefing=briefing,
                    event=event,
                    round_number=round_number,
                    observable_history=compressed_history,
                    graph_nodes=graph_nodes,
                    your_previous_moves=private_memory.get(actor_name, [])[-2:],
                    messages_addressed_to_you=pending_messages.get(actor_name, []),
                    moves_that_targeted_you=pending_targeted.get(actor_name, []),
                    mode=mode,
                    language=language,
                    monitor_callback=monitor_callback,
                    stream_api_output=allow_stream,
                    cancel_event=cancel_event,
                )

            moves_by_actor: dict[str, Any] = {}
            run_parallel = self.parallel_rounds and len(actors) > 1
            if run_parallel:
                # Concurrent calls: disable streaming so monitor output doesn't interleave.
                with ThreadPoolExecutor(max_workers=min(self.parallel_workers, len(actors))) as pool:
                    futures = {
                        actor_name: pool.submit(make_move, actor_name, briefing, False)
                        for actor_name, briefing in actors
                    }
                    for actor_name, future in futures.items():
                        try:
                            moves_by_actor[actor_name] = future.result()
                        except Exception as exc:
                            if cancel_event and cancel_event.is_set():
                                raise
                            emit(f"[rounds] {actor_name} move failed this round, skipping: {exc}\n")
            else:
                for actor_name, briefing in actors:
                    try:
                        moves_by_actor[actor_name] = make_move(actor_name, briefing, stream_api_output)
                    except Exception as exc:
                        if cancel_event and cancel_event.is_set():
                            raise
                        emit(f"[rounds] {actor_name} move failed this round, skipping: {exc}\n")

            round_actions: list[RoundAction] = []
            public_moves: list[dict[str, Any]] = []
            # Keep this round's inbox so we can check whether each actor answered it.
            prior_inbox = pending_messages
            pending_messages = {}
            pending_targeted = {}
            for actor_name, _ in actors:
                move = moves_by_actor.get(actor_name)
                if move is None:
                    continue
                received = len(prior_inbox.get(actor_name, []))
                answered = len(getattr(move, "replies", []) or [])
                if received and answered < received:
                    emit(
                        f"[rounds] WARNING: {actor_name} left {received - answered} of "
                        f"{received} message(s) unanswered.\n"
                    )
                # A move whose affects resolve to another actor is a targeted action:
                # the target receives it next round and must visibly respond to it.
                for affected in move.affects:
                    target = match_actor_name(str(affected))
                    if target and target != actor_name:
                        pending_targeted.setdefault(target, []).append(
                            {
                                "from": actor_name,
                                "action": self._clip(move.action, 200),
                                "public_signal": self._clip(move.public_signal, 140),
                            }
                        )
                directed = []
                # Replies are delivered first so a negotiation round-trip completes:
                # the original sender sees the answer in next round's inbox.
                for message in list(getattr(move, "replies", []) or []) + list(move.public_messages):
                    recipient = match_actor_name(message.to)
                    entry = {"from": actor_name, "to": recipient or message.to, "message": message.message}
                    directed.append(entry)
                    if recipient:
                        pending_messages.setdefault(recipient, []).append(entry)
                round_actions.append(
                    RoundAction(
                        actor=actor_name,
                        action=move.action,
                        rationale=move.rationale,
                        affects=move.affects,
                        public_signal=move.public_signal,
                        internal_moves=move.internal_moves,
                        public_messages=[
                            {"to": item["to"], "message": item["message"]} for item in directed
                        ],
                    )
                )
                private_memory.setdefault(actor_name, []).append(
                    {
                        "round": round_number,
                        "action": self._clip(move.action, 220),
                        "private_rationale": self._clip(move.rationale, 220),
                        "internal_moves": [self._clip(item, 120) for item in move.internal_moves[:2]],
                        "messages_you_sent": [
                            {"to": item["to"], "message": self._clip(item["message"], 120)} for item in directed[:2]
                        ],
                    }
                )
                # Only observable information propagates to other actors: no rationale,
                # no internal decisions. Directed public messages ARE observable.
                public_moves.append(
                    {
                        "actor": actor_name,
                        "action": move.action,
                        "public_signal": move.public_signal,
                        "affects": move.affects,
                        "public_messages": directed,
                    }
                )
            if not round_actions:
                raise RuntimeError(f"All actor moves failed in round {round_number}.")

            referee_moves = [
                {
                    "actor": move["actor"],
                    "action": self._clip(move["action"], 240),
                    "public_signal": self._clip(move["public_signal"], 160),
                    "affects": (move.get("affects") or [])[:3],
                }
                for move in public_moves
            ]
            assessment = self.openai_client.generate_round_market_assessment(
                event=event,
                round_number=round_number,
                round_moves=referee_moves,
                observable_history=compressed_history,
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
                "kind": "sector_cluster"
                if ("consensus" in actor_name.casefold() or "합의" in actor_name)
                else "company",
            }
            for actor_name, _ in actors
        ]
        final_record = [
            {
                "round": entry.get("round"),
                "title": self._clip(entry.get("title"), 90),
                "actor_moves": [
                    {
                        "actor": move.get("actor"),
                        "action": self._clip(move.get("action"), 170),
                        "public_signal": self._clip(move.get("public_signal"), 110),
                    }
                    for move in (entry.get("actor_moves") or [])
                ],
                "market_effects": [self._clip(e, 140) for e in (entry.get("market_effects") or [])[:3]],
                "bottlenecks": [self._clip(b, 70) for b in (entry.get("bottlenecks") or [])[:3]],
            }
            for entry in observable_history
        ]
        final = self.openai_client.generate_round_final_synthesis(
            event=event,
            rounds_record=final_record,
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
        briefing = {
            "business_model": profile.get("business_model", ""),
            "stance": profile.get("management_stance", ""),
            "track_record": (profile.get("crisis_track_record") or [])[:3],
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
        # Empty fields are pure prompt weight: drop them rather than sending nulls.
        return {
            key: value
            for key, value in briefing.items()
            if value not in ("", None, [], {})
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
