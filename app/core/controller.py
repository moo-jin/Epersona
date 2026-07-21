from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from app.core.cache_reuse import (
    build_warm_event_reference,
    cache_request_metadata,
    classify_scenario_type,
    evaluate_cache_reuse_shadow,
    find_reuse_decision,
    load_semantic_event_evidence,
    normalize_event_text,
)
from app.core.comparator import ComparisonSynthesizer
from app.core.evidence_quality import combine_quality_reports, evaluate_context_bundle_quality
from app.core.formatter import Formatter
from app.core.layered_graph import (
    LayeredGraphValidationError,
    base_graph_cache_path,
    base_graph_hash,
    event_overlay_cache_path,
    read_base_graph_cache,
    read_event_overlay_cache,
    resolve_layered_graph,
    write_base_graph_cache,
    write_event_overlay_cache,
)
from app.core.prompt_builder import PromptBuilder
from app.core.schemas import (
    BehaviorFramework,
    CacheReuseApplication,
    CacheReuseShadowReport,
    CompanyProfile,
    ContextBundle,
    EventContext,
    EventEvidence,
    EventJudgment,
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
    EVENT_EVIDENCE_CACHE_DIR,
    EVENT_JUDGMENT_CACHE_DIR,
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
        # Web-search-backed fact layers get longer TTLs; judgment layers regenerate cheaply without web search.
        self.macro_context_ttl_hours = int(os.getenv("MACRO_CONTEXT_TTL_HOURS", "48"))
        self.behavior_framework_ttl_hours = int(os.getenv("BEHAVIOR_FRAMEWORK_TTL_HOURS", "720"))
        self.company_profile_ttl_hours = int(os.getenv("COMPANY_PROFILE_TTL_HOURS", "168"))
        self.event_context_ttl_hours = int(os.getenv("EVENT_CONTEXT_TTL_HOURS", "24"))
        self.event_evidence_ttl_hours = int(os.getenv("EVENT_EVIDENCE_TTL_HOURS", "72"))
        self.event_judgment_ttl_hours = int(os.getenv("EVENT_JUDGMENT_TTL_HOURS", "24"))
        self.round_simulation_round_count = max(2, int(os.getenv("ROUND_SIMULATION_ROUND_COUNT", "5")))
        self.layered_value_chain_enabled = (
            os.getenv("LAYERED_VALUE_CHAIN", "true").strip().casefold() not in {"0", "false", "no", "off"}
        )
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
        reuse_shadow_report: CacheReuseShadowReport | None = None,
        prefetched_event_evidence: EventEvidence | None = None,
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

        reuse_shadow_report = reuse_shadow_report or evaluate_cache_reuse_shadow(
            event=event,
            companies=[company_name],
            mode=mode,
            language=language,
            bypass_cache=bypass_cache,
        )
        request_metadata = cache_request_metadata(reuse_shadow_report.signature)
        reuse_applications: list[CacheReuseApplication] = []

        check_cancel("input validation")
        status("Step 0/3: checking layered context cache...")
        scenario_type = self._scenario_type(event)
        # Exact cache keys use the normalized event so punctuation/casing-only differences share caches.
        canonical_event = normalize_event_text(event)
        macro_cache_path = MACRO_CONTEXT_CACHE_DIR / f"{cache_key('global_corporate_markets', language)}.json"
        behavior_cache_path = BEHAVIOR_FRAMEWORK_CACHE_DIR / f"{cache_key(scenario_type, language)}.json"
        company_cache_path = COMPANY_PROFILE_CACHE_DIR / f"{cache_key(company_name, language)}.json"
        event_cache_path = EVENT_CONTEXT_CACHE_DIR / f"{cache_key(company_name, canonical_event, language)}.json"
        event_evidence_cache_path = EVENT_EVIDENCE_CACHE_DIR / f"{cache_key(company_name, canonical_event, language)}.json"

        if monitor_callback:
            monitor_callback(f"[cache] macro_context={macro_cache_path}\n")
            monitor_callback(f"[cache] behavior_framework={behavior_cache_path}\n")
            monitor_callback(f"[cache] company_profile={company_cache_path}\n")
            monitor_callback(f"[cache] event_context={event_cache_path}\n")
            monitor_callback(f"[cache] event_evidence={event_evidence_cache_path}\n")

        macro_context = None
        behavior_framework = None
        company_profile = None
        event_context = None
        event_evidence: EventEvidence | None = None
        event_judgment: EventJudgment | None = None

        if not bypass_cache:
            macro_context = read_cache(macro_cache_path, MacroContext, self.macro_context_ttl_hours)
            behavior_framework = read_cache(
                behavior_cache_path,
                BehaviorFramework,
                self.behavior_framework_ttl_hours,
            )
            company_profile = read_cache(company_cache_path, CompanyProfile, self.company_profile_ttl_hours)
            event_evidence = read_cache(
                event_evidence_cache_path,
                EventEvidence,
                self.event_evidence_ttl_hours,
            )
            if event_evidence is None:
                event_context = read_cache(event_cache_path, EventContext, self.event_context_ttl_hours)
                if event_context is not None:
                    event_evidence = event_context.to_evidence()
                    event_judgment = event_context.to_judgment()
            if event_evidence is not None and event_evidence.company_name.casefold() != company_name.casefold():
                if monitor_callback:
                    monitor_callback("[cache] event evidence company mismatch; treating cache as miss.\n")
                event_context = None
                event_evidence = None
                event_judgment = None
            if monitor_callback:
                monitor_callback(f"[cache] macro context hit={macro_context is not None}\n")
                monitor_callback(f"[cache] behavior framework hit={behavior_framework is not None}\n")
                monitor_callback(f"[cache] company profile hit={company_profile is not None}\n")
                monitor_callback(f"[cache] event evidence hit={event_evidence is not None}\n")
                monitor_callback(f"[cache] legacy event context hit={event_context is not None}\n")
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
            write_cache(macro_cache_path, macro_context, metadata=request_metadata)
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
            write_cache(behavior_cache_path, behavior_framework, metadata=request_metadata)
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
            write_cache(company_cache_path, company_profile, metadata=request_metadata)
        else:
            status("Step 1/3: loaded company profile from cache.")

        check_cancel("after company profile")
        warm_event_reference = None
        evidence_was_generated = False
        judgment_was_generated = False
        legacy_event_context_loaded = event_context is not None
        if (
            event_evidence is None
            and prefetched_event_evidence is not None
            and prefetched_event_evidence.company_name.casefold() == company_name.casefold()
        ):
            event_evidence = prefetched_event_evidence
            evidence_was_generated = True
            status("Step 1/3: using event evidence from shared batched research.")
            if monitor_callback:
                monitor_callback("[event-batch] prefetched shared evidence applied.\n")
        event_reuse_decision = find_reuse_decision(
            reuse_shadow_report,
            "event_evidence",
            company_name,
        )
        if event_evidence is None and not bypass_cache and event_reuse_decision:
            if event_reuse_decision.application == "full_reuse":
                candidate = load_semantic_event_evidence(event_reuse_decision)
                if candidate and candidate.company_name.casefold() == company_name.casefold():
                    event_evidence = candidate
                    evidence_was_generated = True
                    reuse_applications.append(
                        CacheReuseApplication(
                            cache_type="event_evidence",
                            target=company_name,
                            action="semantic_hard",
                            source_filename=event_reuse_decision.matched_filename,
                            reason=f"Evidence reused; event judgment remains independently keyed. {event_reuse_decision.reason}",
                        )
                    )
                    status("Step 1/3: loaded semantically equivalent event evidence from cache.")
                    if monitor_callback:
                        monitor_callback(
                            "[cache-reuse] event evidence semantic hard applied "
                            f"from {event_reuse_decision.matched_filename}.\n"
                        )
            elif event_reuse_decision.application == "warm_reference":
                warm_event_reference = build_warm_event_reference(event_reuse_decision)

        if event_evidence is None:
            status(f"Step 1/3: refreshing event evidence and initial judgment {research_mode}...")
            generated_context = self.prompt_builder.build_event_context(
                company_name=company_name,
                event=event,
                language=language,
                reuse_reference=warm_event_reference,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            event_evidence = generated_context.to_evidence().model_copy(update={"company_name": company_name})
            event_judgment = generated_context.to_judgment().model_copy(update={"company_name": company_name})
            evidence_was_generated = True
            judgment_was_generated = True
            if warm_event_reference and event_reuse_decision:
                reuse_applications.append(
                    CacheReuseApplication(
                        cache_type="event_evidence",
                        target=company_name,
                        action="warm_reference",
                        source_filename=event_reuse_decision.matched_filename,
                        reason=f"Prior evidence informed fresh evidence and judgment generation. {event_reuse_decision.reason}",
                    )
                )
                if monitor_callback:
                    monitor_callback(
                        "[cache-reuse] event evidence warm reference applied "
                        f"from {event_reuse_decision.matched_filename}; evidence and judgment regenerated.\n"
                    )

        if event_evidence is None:
            raise RuntimeError("event evidence was not produced")
        if evidence_was_generated or legacy_event_context_loaded:
            write_cache(
                event_evidence_cache_path,
                event_evidence,
                metadata={**request_metadata, "artifact_role": "evidence"},
            )

        evidence_hash = payload_hash(model_to_dict(event_evidence))
        event_judgment_cache_path = EVENT_JUDGMENT_CACHE_DIR / (
            f"{cache_key(company_name, canonical_event, language, evidence_hash)}.json"
        )
        if monitor_callback:
            monitor_callback(f"[cache] event_evidence_hash={evidence_hash}\n")
            monitor_callback(f"[cache] event_judgment={event_judgment_cache_path}\n")

        if event_judgment is None and not bypass_cache:
            event_judgment = read_cache(
                event_judgment_cache_path,
                EventJudgment,
                self.event_judgment_ttl_hours,
            )
            if event_judgment is not None and event_judgment.company_name.casefold() != company_name.casefold():
                if monitor_callback:
                    monitor_callback("[cache] event judgment company mismatch; treating cache as miss.\n")
                event_judgment = None
            if monitor_callback:
                monitor_callback(f"[cache] event judgment hit={event_judgment is not None}\n")

        if event_judgment is None:
            status("Step 1/3: generating evidence-grounded event judgment...")
            event_judgment = self.prompt_builder.build_event_judgment(
                company_name=company_name,
                event=event,
                evidence=event_evidence,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            event_judgment = event_judgment.model_copy(update={"company_name": company_name})
            judgment_was_generated = True

        if judgment_was_generated or legacy_event_context_loaded:
            write_cache(
                event_judgment_cache_path,
                event_judgment,
                metadata={
                    **request_metadata,
                    "artifact_role": "judgment",
                    "event_evidence_hash": evidence_hash,
                },
            )

        event_context = EventContext.from_parts(event_evidence, event_judgment)
        if legacy_event_context_loaded:
            status("Step 1/3: migrated legacy event context into evidence and judgment caches.")
        elif not evidence_was_generated and not judgment_was_generated:
            status("Step 1/3: loaded event evidence and judgment from exact caches.")

        context_bundle = ContextBundle(
            company_name=company_name,
            event=event,
            macro_context=macro_context,
            behavior_framework=behavior_framework,
            company_profile=company_profile,
            event_context=event_context,
        )
        prompt_bundle = PromptBundle.from_context_bundle(context_bundle)
        legacy_prompt_cache_path = PROMPT_CACHE_DIR / f"{cache_key(company_name, canonical_event, language)}.json"
        write_cache(legacy_prompt_cache_path, prompt_bundle, metadata=request_metadata)

        # Hash over the canonical event so downstream caches survive punctuation-only rephrasings;
        # the raw event still reaches prompts untouched via context_bundle.
        context_hash_payload = model_to_dict(context_bundle)
        context_hash_payload["event"] = canonical_event
        context_hash = payload_hash(context_hash_payload)
        simulation_cache_path = SIMULATION_CACHE_DIR / f"{cache_key(company_name, canonical_event, mode, language, context_hash)}.json"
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
            write_cache(simulation_cache_path, simulation, metadata=request_metadata)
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
            reuse_shadow_report=reuse_shadow_report,
            reuse_applications=reuse_applications,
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
        canonical_event = normalize_event_text(event)

        reuse_shadow_report = evaluate_cache_reuse_shadow(
            event=event,
            companies=companies,
            mode=mode,
            language=language,
            bypass_cache=bypass_cache,
        )
        company_shadow_reports = {
            company: evaluate_cache_reuse_shadow(
                event=event,
                companies=[company],
                mode=mode,
                language=language,
                bypass_cache=bypass_cache,
            )
            for company in companies
        }
        request_metadata = cache_request_metadata(reuse_shadow_report.signature)

        status(f"Multi-company comparison: analyzing {len(companies)} companies...")
        check_cancel("before shared event research")
        prefetched_evidence = self._prefetch_event_evidence(
            companies=companies,
            event=event,
            canonical_event=canonical_event,
            language=language,
            bypass_cache=bypass_cache,
            company_shadow_reports=company_shadow_reports,
            status=status,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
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
                    reuse_shadow_report=company_shadow_reports[company_name],
                    prefetched_event_evidence=prefetched_evidence.get(company_name.casefold()),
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
        # Prompts receive the raw event; hashes use the canonical event so cache identity
        # is stable across punctuation-only rephrasings.
        combined_hash_payload = [
            {**item, "context_bundle": {**item["context_bundle"], "event": canonical_event}}
            for item in combined_payload
        ]
        # Prompts get compact highlights; hashes keep the full bundles for cache identity.
        compact_prompt_payload = [self._compact_company_prompt_payload(result) for result in company_results]
        comparison_hash = payload_hash(combined_hash_payload)
        comparison_cache_path = COMPARISON_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), canonical_event, mode, language, comparison_hash)}.json"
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
            comparison = self.comparator.compare(
                event=event,
                company_payloads=compact_prompt_payload,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(comparison_cache_path, comparison, metadata=request_metadata)
        else:
            status("Loaded multi-company comparison from cache.")

        interaction_hash = payload_hash(
            {
                "contract_version": INTERACTION_GRAPH_CONTRACT_VERSION,
                "company_payloads": combined_hash_payload,
                "comparison": model_to_dict(comparison),
            }
        )
        interaction_cache_path = INTERACTION_GRAPH_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), canonical_event, mode, language, interaction_hash)}.json"
        )
        interaction_graph = None
        if not bypass_cache:
            interaction_graph = read_cache(interaction_cache_path, InteractionGraph, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] interaction graph hit={interaction_graph is not None}\n")
        if interaction_graph is None and self.layered_value_chain_enabled:
            interaction_graph = self._build_layered_interaction_graph(
                companies=companies,
                event=event,
                company_results=company_results,
                comparison=comparison,
                mode=mode,
                language=language,
                bypass_cache=bypass_cache,
                request_metadata=request_metadata,
                status=status,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            if interaction_graph is not None:
                write_cache(interaction_cache_path, interaction_graph, metadata=request_metadata)
        if interaction_graph is None:
            status("Building interaction graph...")
            interaction_graph = self.comparator.build_interaction_graph(
                event=event,
                company_payloads=compact_prompt_payload,
                comparison=comparison,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(interaction_cache_path, interaction_graph, metadata=request_metadata)

        round_hash = payload_hash(
            {
                "contract_version": ROUND_SIMULATION_CONTRACT_VERSION,
                "company_payloads": combined_hash_payload,
                "comparison": model_to_dict(comparison),
                "interaction_graph": model_to_dict(interaction_graph),
                "round_count": self.round_simulation_round_count,
            }
        )
        round_cache_path = ROUND_SIMULATION_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), canonical_event, mode, language, round_hash)}.json"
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
                company_payloads=compact_prompt_payload,
                comparison=comparison,
                interaction_graph=interaction_graph,
                mode=mode,
                language=language,
                round_count=self.round_simulation_round_count,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(round_cache_path, round_simulation, metadata=request_metadata)

        scenario_hash = payload_hash(
            {
                "contract_version": SCENARIO_BRANCH_CONTRACT_VERSION,
                "comparison": model_to_dict(comparison),
                "interaction_graph": model_to_dict(interaction_graph),
                "round_simulation": model_to_dict(round_simulation),
            }
        )
        scenario_cache_path = SCENARIO_BRANCH_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), canonical_event, mode, language, scenario_hash)}.json"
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
            write_cache(scenario_cache_path, scenario_branches, metadata=request_metadata)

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
            reuse_shadow_report=reuse_shadow_report,
            reuse_applications=[
                application
                for result in company_results
                for application in result.reuse_applications
            ],
        )

    @staticmethod
    def _compact_profile_payload(profile: CompanyProfile) -> dict[str, Any]:
        return {
            "company_name": profile.company_name,
            "business_model": profile.business_model,
            "revenue_drivers": profile.revenue_drivers,
            "major_products": profile.major_products,
            "major_customers": profile.major_customers,
            "supply_chain_dependencies": profile.supply_chain_dependencies,
            "strategic_priorities": profile.strategic_priorities,
            "risks": profile.risks,
        }

    @staticmethod
    def _compact_company_prompt_payload(result: SimulationRunResult) -> dict[str, Any]:
        """Compact per-company payload for multi-company prompts.

        The full context bundle repeats the identical macro context and behavior framework
        for every company and carries evidence source URLs, which blows past strict
        per-request token limits (e.g. Groq free tier 12k TPM). The simulations already
        internalized that context, so downstream synthesis stages get highlights only.
        """
        bundle = result.context_bundle
        event_context = bundle.event_context
        return {
            "company": result.simulation.company,
            "company_profile": AppController._compact_profile_payload(bundle.company_profile),
            "event_context": {
                "event_summary": event_context.event_summary,
                "affected_segments": event_context.affected_segments,
                "pressure_points": event_context.pressure_points,
                "likely_constraints": event_context.likely_constraints,
                "unknowns": event_context.unknowns,
                "evidence_claims": [item.claim for item in event_context.evidence_summary[:6]],
            },
            "simulation": model_to_dict(result.simulation),
        }

    def _build_layered_interaction_graph(
        self,
        companies: list[str],
        event: str,
        company_results: list[SimulationRunResult],
        comparison: MultiCompanyComparison,
        mode: str,
        language: str,
        bypass_cache: bool,
        request_metadata: dict[str, Any],
        status: Callable[[str], None],
        monitor_callback: Callable[[str], None] | None,
        stream_api_output: bool,
        cancel_event: threading.Event | None,
    ) -> InteractionGraph | None:
        """Generate the interaction graph as Base (event-independent, long TTL) plus event Overlay.

        The base layer is keyed by company set and profile hash, so different events on the same
        companies only pay for the overlay call. Any generation or contract-validation failure
        falls back to the legacy single-shot interaction graph (returns None).
        """
        try:
            profile_hash = payload_hash(
                [model_to_dict(result.context_bundle.company_profile) for result in company_results]
            )
            compact_profiles = [
                self._compact_profile_payload(result.context_bundle.company_profile) for result in company_results
            ]
            base_path = base_graph_cache_path(companies, language, profile_hash)
            base_graph = None if bypass_cache else read_base_graph_cache(base_path)
            if monitor_callback:
                monitor_callback(f"[cache] base value chain hit={base_graph is not None}\n")
            if base_graph is None:
                status("Building event-independent base value chain...")
                base_graph = self.comparator.build_base_value_chain(
                    company_names=companies,
                    company_profiles=compact_profiles,
                    mode=mode,
                    language=language,
                    monitor_callback=monitor_callback,
                    stream_api_output=stream_api_output,
                    cancel_event=cancel_event,
                )
                # The company scope is our contract, not the model's; pinning it makes validation
                # fail loudly when the model omitted a required company node.
                base_graph = base_graph.model_copy(update={"companies": list(companies)})
                write_base_graph_cache(base_path, base_graph, request_metadata)
            base_hash = base_graph_hash(base_graph)

            evidence_hash = payload_hash(
                [model_to_dict(result.context_bundle.event_context.to_evidence()) for result in company_results]
            )
            judgment_hash = payload_hash(
                [model_to_dict(result.context_bundle.event_context.to_judgment()) for result in company_results]
            )
            simulation_hash = payload_hash([model_to_dict(result.simulation) for result in company_results])
            comparison_hash = payload_hash(model_to_dict(comparison))
            overlay_path = event_overlay_cache_path(
                companies,
                language,
                mode,
                base_hash,
                evidence_hash,
                judgment_hash,
                simulation_hash,
                comparison_hash,
            )
            overlay = None if bypass_cache else read_event_overlay_cache(overlay_path)
            if monitor_callback:
                monitor_callback(f"[cache] event graph overlay hit={overlay is not None}\n")
            if overlay is None:
                status("Layering event shock onto base value chain...")
                overlay_payloads = [
                    self._compact_company_prompt_payload(result) for result in company_results
                ]
                overlay = self.comparator.build_event_shock_overlay(
                    event=event,
                    base_graph=base_graph,
                    base_graph_hash=base_hash,
                    company_payloads=overlay_payloads,
                    comparison=comparison,
                    mode=mode,
                    language=language,
                    monitor_callback=monitor_callback,
                    stream_api_output=stream_api_output,
                    cancel_event=cancel_event,
                )
                overlay = overlay.model_copy(
                    update={"base_graph_hash": base_hash, "companies": list(base_graph.companies)}
                )
            artifacts = resolve_layered_graph(base_graph, overlay)
            write_event_overlay_cache(overlay_path, overlay, request_metadata)
            status("Resolved layered value chain into interaction graph.")
            return artifacts.resolved_graph
        except SimulationCancelledError:
            raise
        except LayeredGraphValidationError as error:
            if monitor_callback:
                monitor_callback(
                    f"[layered-graph] contract validation failed ({error}); using legacy interaction graph.\n"
                )
            return None
        except Exception as error:  # noqa: BLE001 - layered generation is optional; the legacy path still works
            if monitor_callback:
                monitor_callback(f"[layered-graph] generation failed ({error}); using legacy interaction graph.\n")
            return None

    def _prefetch_event_evidence(
        self,
        companies: list[str],
        event: str,
        canonical_event: str,
        language: str,
        bypass_cache: bool,
        company_shadow_reports: dict[str, CacheReuseShadowReport],
        status: Callable[[str], None],
        monitor_callback: Callable[[str], None] | None,
        stream_api_output: bool,
        cancel_event: threading.Event | None,
    ) -> dict[str, EventEvidence]:
        """Run one shared web research pass for every company that has no reusable evidence.

        Returns evidence keyed by casefolded company name. Web search is the cost bottleneck,
        so N per-company research calls collapse into a single batched call; judgments are
        still generated per company without web search. Any failure falls back to the
        per-company research path inside run_simulation.
        """
        needed: list[str] = []
        for company_name in companies:
            if not bypass_cache:
                evidence_path = EVENT_EVIDENCE_CACHE_DIR / f"{cache_key(company_name, canonical_event, language)}.json"
                cached = read_cache(evidence_path, EventEvidence, self.event_evidence_ttl_hours)
                if cached is not None and cached.company_name.casefold() == company_name.casefold():
                    continue
                legacy_path = EVENT_CONTEXT_CACHE_DIR / f"{cache_key(company_name, canonical_event, language)}.json"
                legacy = read_cache(legacy_path, EventContext, self.event_context_ttl_hours)
                if legacy is not None and legacy.company_name.casefold() == company_name.casefold():
                    continue
                decision = find_reuse_decision(
                    company_shadow_reports[company_name],
                    "event_evidence",
                    company_name,
                )
                if decision and decision.application == "full_reuse":
                    continue
            needed.append(company_name)

        if len(needed) < 2:
            return {}

        status(f"Shared event research: one web search covering {len(needed)} companies...")
        try:
            batch = self.prompt_builder.build_event_evidence_batch(
                company_names=needed,
                event=event,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
        except SimulationCancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - batching is an optimization, never a hard dependency
            if monitor_callback:
                monitor_callback(
                    f"[event-batch] shared research failed ({error}); falling back to per-company research.\n"
                )
            return {}

        prefetched: dict[str, EventEvidence] = {}
        for company_name in needed:
            item = batch.find(company_name)
            if item is None:
                if monitor_callback:
                    monitor_callback(
                        f"[event-batch] no evidence returned for {company_name}; will research individually.\n"
                    )
                continue
            prefetched[company_name.casefold()] = item.model_copy(update={"company_name": company_name})
        return prefetched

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
        return classify_scenario_type(event)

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
