from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

from app.core.comparator import ComparisonSynthesizer
from app.core.evidence_quality import combine_quality_reports, evaluate_context_bundle_quality
from app.core.formatter import Formatter
from app.core.prompt_builder import PromptBuilder
from app.core.schemas import (
    BehaviorFramework,
    CompanyProfile,
    ContextBundle,
    EventContext,
    InteractionGraph,
    MacroContext,
    MultiCompanyComparison,
    MultiCompanyRunResult,
    PromptBundle,
    RoundSimulation,
    ScenarioBranches,
    SimulationResponse,
    SimulationRunResult,
)
from app.core.simulator import Simulator
from app.services.openai_client import OpenAIClient
from app.utils.errors import InputValidationError, SimulationCancelledError
from app.utils.file_utils import (
    BEHAVIOR_FRAMEWORK_CACHE_DIR,
    COMPANY_PROFILE_CACHE_DIR,
    COMPARISON_CACHE_DIR,
    EVENT_CONTEXT_CACHE_DIR,
    INTERACTION_GRAPH_CACHE_DIR,
    MACRO_CONTEXT_CACHE_DIR,
    PROMPT_CACHE_DIR,
    ROUND_SIMULATION_CACHE_DIR,
    SCENARIO_BRANCH_CACHE_DIR,
    SIMULATION_CACHE_DIR,
    cache_key,
    default_output_path,
    ensure_app_dirs,
    model_to_dict,
    payload_hash,
    read_cache,
    write_cache,
    write_json,
)


INTERACTION_GRAPH_CONTRACT_VERSION = "value_chain_v3"
ROUND_SIMULATION_CONTRACT_VERSION = "value_chain_v3"
SCENARIO_BRANCH_CONTRACT_VERSION = "value_chain_v3"


class AppController:
    def __init__(
        self,
        prompt_builder: PromptBuilder | None = None,
        simulator: Simulator | None = None,
        comparator: ComparisonSynthesizer | None = None,
        formatter: Formatter | None = None,
        default_model: str | None = None,
        high_quality_model: str | None = None,
        web_search_tool: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        load_dotenv()
        ensure_app_dirs()
        openai_client = OpenAIClient(
            default_model=default_model,
            high_quality_model=high_quality_model,
            web_search_tool=web_search_tool,
            timeout_seconds=timeout_seconds,
        )
        self.prompt_builder = prompt_builder or PromptBuilder(openai_client=openai_client)
        self.simulator = simulator or Simulator(openai_client=openai_client)
        self.comparator = comparator or ComparisonSynthesizer(openai_client=openai_client)
        self.formatter = formatter or Formatter()
        self.cache_ttl_hours = int(os.getenv("CACHE_TTL_HOURS", "24"))
        self.macro_context_ttl_hours = int(os.getenv("MACRO_CONTEXT_TTL_HOURS", "24"))
        self.behavior_framework_ttl_hours = int(os.getenv("BEHAVIOR_FRAMEWORK_TTL_HOURS", "720"))
        self.company_profile_ttl_hours = int(os.getenv("COMPANY_PROFILE_TTL_HOURS", "168"))
        self.event_context_ttl_hours = int(os.getenv("EVENT_CONTEXT_TTL_HOURS", "24"))
        self.uses_web_search = bool(openai_client.web_search_tool)

    def run_simulation(
        self,
        company_name: str,
        event: str,
        mode: str = "fast",
        language: str = "default",
        bypass_cache: bool = False,
        status_callback: Callable[[str], None] | None = None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> SimulationRunResult:
        def check_cancel(stage: str) -> None:
            if cancel_event and cancel_event.is_set():
                if monitor_callback:
                    monitor_callback(f"\n[cancel] Stop requested at {stage}.\n")
                raise SimulationCancelledError("Simulation stopped by user.")

        def status(message: str) -> None:
            check_cancel("status update")
            if status_callback:
                status_callback(message)
            if monitor_callback:
                monitor_callback(f"\n[status] {message}\n")

        company_name = company_name.strip()
        event = event.strip()
        if not company_name or not event:
            raise InputValidationError("Enter both company name and event.")

        check_cancel("input validation")
        status("Step 0/3: checking layered context cache...")
        scenario_type = self._scenario_type(event)
        macro_cache_path = MACRO_CONTEXT_CACHE_DIR / f"{cache_key('global_corporate_markets', language)}.json"
        behavior_cache_path = BEHAVIOR_FRAMEWORK_CACHE_DIR / f"{cache_key(scenario_type, language)}.json"
        company_cache_path = COMPANY_PROFILE_CACHE_DIR / f"{cache_key(company_name, language)}.json"
        event_cache_path = EVENT_CONTEXT_CACHE_DIR / f"{cache_key(company_name, event, language)}.json"

        if monitor_callback:
            monitor_callback(f"[cache] macro_context={macro_cache_path}\n")
            monitor_callback(f"[cache] behavior_framework={behavior_cache_path}\n")
            monitor_callback(f"[cache] company_profile={company_cache_path}\n")
            monitor_callback(f"[cache] event_context={event_cache_path}\n")

        macro_context = None
        behavior_framework = None
        company_profile = None
        event_context = None

        if not bypass_cache:
            macro_context = read_cache(macro_cache_path, MacroContext, self.macro_context_ttl_hours)
            behavior_framework = read_cache(
                behavior_cache_path,
                BehaviorFramework,
                self.behavior_framework_ttl_hours,
            )
            company_profile = read_cache(company_cache_path, CompanyProfile, self.company_profile_ttl_hours)
            event_context = read_cache(event_cache_path, EventContext, self.event_context_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] macro context hit={macro_context is not None}\n")
                monitor_callback(f"[cache] behavior framework hit={behavior_framework is not None}\n")
                monitor_callback(f"[cache] company profile hit={company_profile is not None}\n")
                monitor_callback(f"[cache] event context hit={event_context is not None}\n")
        elif monitor_callback:
            monitor_callback("[cache] bypass enabled; layered context cache will not be read.\n")

        check_cancel("after layered cache check")
        research_mode = "with OpenAI web search" if self.uses_web_search else "without web search"
        if macro_context is None:
            status(f"Step 1/3: refreshing macro context {research_mode}...")
            macro_context = self.prompt_builder.build_macro_context(
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(macro_cache_path, macro_context)
        else:
            status("Step 1/3: loaded macro context from cache.")

        check_cancel("after macro context")
        if behavior_framework is None:
            status(f"Step 1/3: refreshing behavior framework for {scenario_type}...")
            behavior_framework = self.prompt_builder.build_behavior_framework(
                scenario_type=scenario_type,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(behavior_cache_path, behavior_framework)
        else:
            status("Step 1/3: loaded behavior framework from cache.")

        check_cancel("after behavior framework")
        if company_profile is None:
            status(f"Step 1/3: refreshing company profile {research_mode}...")
            company_profile = self.prompt_builder.build_company_profile(
                company_name=company_name,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(company_cache_path, company_profile)
        else:
            status("Step 1/3: loaded company profile from cache.")

        check_cancel("after company profile")
        if event_context is None:
            status(f"Step 1/3: refreshing event context {research_mode}...")
            event_context = self.prompt_builder.build_event_context(
                company_name=company_name,
                event=event,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(event_cache_path, event_context)
        else:
            status("Step 1/3: loaded event context from cache.")

        context_bundle = ContextBundle(
            company_name=company_name,
            event=event,
            macro_context=macro_context,
            behavior_framework=behavior_framework,
            company_profile=company_profile,
            event_context=event_context,
        )
        prompt_bundle = PromptBundle.from_context_bundle(context_bundle)
        legacy_prompt_cache_path = PROMPT_CACHE_DIR / f"{cache_key(company_name, event, language)}.json"
        write_cache(legacy_prompt_cache_path, prompt_bundle)

        context_hash = payload_hash(model_to_dict(context_bundle))
        simulation_cache_path = SIMULATION_CACHE_DIR / f"{cache_key(company_name, event, mode, language, context_hash)}.json"
        if monitor_callback:
            monitor_callback(f"[cache] context_hash={context_hash}\n")
            monitor_callback(f"[cache] simulation={simulation_cache_path}\n")

        simulation = None
        cache_hit = False
        if not bypass_cache:
            simulation = read_cache(simulation_cache_path, SimulationResponse, self.cache_ttl_hours)
            cache_hit = simulation is not None
            if monitor_callback:
                monitor_callback(f"[cache] simulation hit={simulation is not None}\n")

        check_cancel("before simulation")
        if simulation is None:
            status("Step 2/3: generating structured corporate response...")
            simulation = self.simulator.simulate(
                company_name=company_name,
                event=event,
                context_bundle=context_bundle,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            check_cancel("after simulation")
            if monitor_callback:
                monitor_callback("[cache] writing simulation cache.\n")
            write_cache(simulation_cache_path, simulation)
        else:
            status("Step 2/3: loaded simulation from cache.")

        check_cancel("before formatting")
        status("Step 3/3: formatting report...")
        markdown_report = self.formatter.to_markdown(simulation, context_bundle)
        return SimulationRunResult(
            context_bundle=context_bundle,
            prompt_bundle=prompt_bundle,
            simulation=simulation,
            markdown_report=markdown_report,
            evidence_quality=evaluate_context_bundle_quality(context_bundle),
            cache_hit=cache_hit,
        )

    def run_multi_company_comparison(
        self,
        company_names: list[str],
        event: str,
        mode: str = "fast",
        language: str = "default",
        bypass_cache: bool = False,
        status_callback: Callable[[str], None] | None = None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MultiCompanyRunResult:
        def check_cancel(stage: str) -> None:
            if cancel_event and cancel_event.is_set():
                if monitor_callback:
                    monitor_callback(f"\n[cancel] Stop requested at {stage}.\n")
                raise SimulationCancelledError("Simulation stopped by user.")

        def status(message: str) -> None:
            check_cancel("status update")
            if status_callback:
                status_callback(message)
            if monitor_callback:
                monitor_callback(f"\n[status] {message}\n")

        companies = self._normalize_company_names(company_names)
        event = event.strip()
        if len(companies) < 2:
            raise InputValidationError("Select at least two companies for comparison.")
        if not event:
            raise InputValidationError("Enter an event.")

        status(f"Multi-company comparison: analyzing {len(companies)} companies...")
        company_results: list[SimulationRunResult] = []
        for index, company_name in enumerate(companies, start=1):
            check_cancel(f"before company {company_name}")
            status(f"Company {index}/{len(companies)}: {company_name}")
            company_results.append(
                self.run_simulation(
                    company_name=company_name,
                    event=event,
                    mode=mode,
                    language=language,
                    bypass_cache=bypass_cache,
                    status_callback=status_callback,
                    monitor_callback=monitor_callback,
                    stream_api_output=stream_api_output,
                    cancel_event=cancel_event,
                )
            )

        check_cancel("before comparison cache")
        combined_payload = [
            {
                "company": result.simulation.company,
                "context_bundle": model_to_dict(result.context_bundle),
                "simulation": model_to_dict(result.simulation),
            }
            for result in company_results
        ]
        comparison_hash = payload_hash(combined_payload)
        comparison_cache_path = COMPARISON_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), event, mode, language, comparison_hash)}.json"
        )
        if monitor_callback:
            monitor_callback(f"[cache] comparison_hash={comparison_hash}\n")
            monitor_callback(f"[cache] comparison={comparison_cache_path}\n")

        comparison = None
        cache_hit = False
        if not bypass_cache:
            comparison = read_cache(comparison_cache_path, MultiCompanyComparison, self.cache_ttl_hours)
            cache_hit = comparison is not None
            if monitor_callback:
                monitor_callback(f"[cache] comparison hit={cache_hit}\n")

        if comparison is None:
            status("Synthesizing multi-company comparison...")
            company_payloads = [
                {
                    "company": result.simulation.company,
                    "context_bundle": model_to_dict(result.context_bundle),
                    "simulation": model_to_dict(result.simulation),
                }
                for result in company_results
            ]
            comparison = self.comparator.compare(
                event=event,
                company_payloads=company_payloads,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(comparison_cache_path, comparison)
        else:
            status("Loaded multi-company comparison from cache.")

        interaction_hash = payload_hash(
            {
                "contract_version": INTERACTION_GRAPH_CONTRACT_VERSION,
                "company_payloads": combined_payload,
                "comparison": model_to_dict(comparison),
            }
        )
        interaction_cache_path = INTERACTION_GRAPH_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), event, mode, language, interaction_hash)}.json"
        )
        interaction_graph = None
        if not bypass_cache:
            interaction_graph = read_cache(interaction_cache_path, InteractionGraph, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] interaction graph hit={interaction_graph is not None}\n")
        if interaction_graph is None:
            status("Building interaction graph...")
            interaction_graph = self.comparator.build_interaction_graph(
                event=event,
                company_payloads=combined_payload,
                comparison=comparison,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(interaction_cache_path, interaction_graph)

        round_hash = payload_hash(
            {
                "contract_version": ROUND_SIMULATION_CONTRACT_VERSION,
                "company_payloads": combined_payload,
                "comparison": model_to_dict(comparison),
                "interaction_graph": model_to_dict(interaction_graph),
            }
        )
        round_cache_path = ROUND_SIMULATION_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), event, mode, language, round_hash)}.json"
        )
        round_simulation = None
        if not bypass_cache:
            round_simulation = read_cache(round_cache_path, RoundSimulation, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] round simulation hit={round_simulation is not None}\n")
        if round_simulation is None:
            status("Running round-based market simulation...")
            round_simulation = self.comparator.simulate_rounds(
                event=event,
                company_payloads=combined_payload,
                comparison=comparison,
                interaction_graph=interaction_graph,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(round_cache_path, round_simulation)

        scenario_hash = payload_hash(
            {
                "contract_version": SCENARIO_BRANCH_CONTRACT_VERSION,
                "comparison": model_to_dict(comparison),
                "interaction_graph": model_to_dict(interaction_graph),
                "round_simulation": model_to_dict(round_simulation),
            }
        )
        scenario_cache_path = SCENARIO_BRANCH_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), event, mode, language, scenario_hash)}.json"
        )
        scenario_branches = None
        if not bypass_cache:
            scenario_branches = read_cache(scenario_cache_path, ScenarioBranches, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] scenario branches hit={scenario_branches is not None}\n")
        if scenario_branches is None:
            status("Branching scenarios...")
            scenario_branches = self.comparator.branch_scenarios(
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
            write_cache(scenario_cache_path, scenario_branches)

        status("Formatting multi-company comparison...")
        return MultiCompanyRunResult(
            company_results=company_results,
            comparison=comparison,
            comparison_markdown=self.formatter.comparison_to_markdown(comparison),
            interaction_graph=interaction_graph,
            interaction_graph_markdown=self.formatter.interaction_graph_to_markdown(interaction_graph),
            round_simulation=round_simulation,
            round_simulation_markdown=self.formatter.round_simulation_to_markdown(round_simulation),
            scenario_branches=scenario_branches,
            scenario_branches_markdown=self.formatter.scenario_branches_to_markdown(scenario_branches),
            evidence_quality=combine_quality_reports([result.evidence_quality for result in company_results]),
            cache_hit=cache_hit,
        )

    @staticmethod
    def _normalize_company_names(company_names: list[str]) -> list[str]:
        companies: list[str] = []
        seen: set[str] = set()
        for company in company_names:
            normalized = company.strip()
            key = normalized.casefold()
            if normalized and key not in seen:
                seen.add(key)
                companies.append(normalized)
        return companies

    @staticmethod
    def _scenario_type(event: str) -> str:
        lowered = event.casefold()
        if any(term in lowered for term in ("supply", "shortage", "capacity", "logistics", "inventory")):
            return "supply constraint"
        if any(term in lowered for term in ("regulation", "export control", "ban", "tariff", "policy", "antitrust")):
            return "regulatory shock"
        if any(term in lowered for term in ("demand", "slowdown", "boom", "surge", "capex")):
            return "demand shock"
        if any(term in lowered for term in ("competitor", "price war", "new product", "market share")):
            return "competitive pressure"
        if any(term in lowered for term in ("earnings", "margin", "cash flow", "debt", "profit")):
            return "financial pressure"
        return "general corporate event response"

    def save_markdown(self, result: SimulationRunResult, path: Path | None = None) -> Path:
        target = path or default_output_path(result.simulation.company, "md")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result.markdown_report, encoding="utf-8")
        return target

    def save_json(self, result: SimulationRunResult, path: Path | None = None) -> Path:
        target = path or default_output_path(result.simulation.company, "json")
        write_json(
            target,
            {
                "context_bundle": model_to_dict(result.context_bundle),
                "prompt_bundle": model_to_dict(result.prompt_bundle),
                "simulation": model_to_dict(result.simulation),
                "evidence_quality": model_to_dict(result.evidence_quality),
                "cache_hit": result.cache_hit,
            },
        )
        return target

    def save_prompt_bundle(self, result: SimulationRunResult, path: Path | None = None) -> Path:
        target = path or default_output_path(f"{result.context_bundle.company_name}_context_bundle", "json")
        write_json(target, model_to_dict(result.context_bundle))
        return target
