from __future__ import annotations

import threading
from typing import Callable

from app.core.schemas import (
    BaseValueChainGraph,
    EventShockOverlay,
    InteractionGraph,
    MultiCompanyComparison,
    RoundSimulation,
    ScenarioBranches,
)
from app.services.openai_client import OpenAIClient


class ComparisonSynthesizer:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()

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

    def build_base_value_chain(
        self,
        company_names: list[str],
        company_profiles: list[dict],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> BaseValueChainGraph:
        return self.openai_client.generate_base_value_chain(
            company_names=company_names,
            company_profiles=company_profiles,
            mode=mode,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def build_event_shock_overlay(
        self,
        event: str,
        base_graph: BaseValueChainGraph,
        base_graph_hash: str,
        company_payloads: list[dict],
        comparison: MultiCompanyComparison,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventShockOverlay:
        return self.openai_client.generate_event_shock_overlay(
            event=event,
            base_graph=base_graph,
            base_graph_hash=base_graph_hash,
            company_payloads=company_payloads,
            comparison=comparison,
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
        mode: str = "fast",
        language: str = "default",
        round_count: int = 5,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundSimulation:
        return self.openai_client.generate_round_simulation(
            event=event,
            company_payloads=company_payloads,
            comparison=comparison,
            interaction_graph=interaction_graph,
            mode=mode,
            language=language,
            round_count=round_count,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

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
