from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
from pathlib import Path
from typing import Any, Callable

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
    ClusterClassificationResponse,
    CompanyClassification,
    CompanyDiscoveryResponse,
    CompetitorLinkResponse,
    EcosystemClusterResponse,
)
from app.core.simulator import Simulator
from app.core.taxonomy import consensus_display_name, sector_label, stage_label
from app.services.openai_client import OpenAIClient
from app.utils.errors import InputValidationError, SimulationCancelledError
from app.utils.file_utils import (
    BEHAVIOR_FRAMEWORK_CACHE_DIR,
    CLASSIFICATION_CACHE_DIR,
    COMPANY_PROFILE_CACHE_DIR,
    COMPARISON_CACHE_DIR,
    CONSENSUS_CACHE_DIR,
    EVENT_CONTEXT_CACHE_DIR,
    INTERACTION_GRAPH_CACHE_DIR,
    MACRO_CONTEXT_CACHE_DIR,
    PROMPT_CACHE_DIR,
    ROUND_SIMULATION_CACHE_DIR,
    SCENARIO_BRANCH_CACHE_DIR,
    SIMULATION_CACHE_DIR,
    append_event_registry,
    cache_key,
    default_output_path,
    ensure_app_dirs,
    load_event_registry,
    model_to_dict,
    payload_hash,
    read_cache,
    write_cache,
    write_json,
)


INTERACTION_GRAPH_CONTRACT_VERSION = "value_chain_v5"
ROUND_SIMULATION_CONTRACT_VERSION = "value_chain_v9"
SCENARIO_BRANCH_CONTRACT_VERSION = "value_chain_v8"

# Pure legal-entity words: safe to drop from the END of a name when comparing
# for identity ("SK Hynix Inc." == "SK hynix"). Industry-descriptive words
# (Electronics, Semiconductor, Technology...) are deliberately excluded —
# stripping those risks collapsing genuinely distinct sister companies
# (e.g. "Samsung Electronics" vs "Samsung C&T").
_COMPANY_LEGAL_SUFFIXES = frozenset({
    "incorporated", "corporation", "holdings", "holding", "limited",
    "company", "corp", "inc", "ltd", "plc", "llc", "co",
})
_COMPANY_ACRONYM_STOPWORDS = frozenset({"of", "and", "the", "for", "&"})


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
        self.openai_client = openai_client
        self.prompt_builder = prompt_builder or PromptBuilder(openai_client=openai_client)
        self.simulator = simulator or Simulator(openai_client=openai_client)
        self.comparator = comparator or ComparisonSynthesizer(openai_client=openai_client)
        self.formatter = formatter or Formatter()
        self.cache_ttl_hours = int(os.getenv("CACHE_TTL_HOURS", "24"))
        self.macro_context_ttl_hours = int(os.getenv("MACRO_CONTEXT_TTL_HOURS", "24"))
        self.behavior_framework_ttl_hours = int(os.getenv("BEHAVIOR_FRAMEWORK_TTL_HOURS", "720"))
        self.company_profile_ttl_hours = int(os.getenv("COMPANY_PROFILE_TTL_HOURS", "168"))
        self.event_context_ttl_hours = int(os.getenv("EVENT_CONTEXT_TTL_HOURS", "24"))
        self.discovery_min_companies = max(2, int(os.getenv("DISCOVERY_MIN_COMPANIES", "5")))
        self.discovery_max_companies = max(
            self.discovery_min_companies, int(os.getenv("DISCOVERY_MAX_COMPANIES", "8"))
        )
        self.competitor_link_max = max(0, int(os.getenv("COMPETITOR_LINK_MAX", "4")))
        self.competitor_link_per_company = max(1, int(os.getenv("COMPETITOR_LINK_PER_COMPANY", "2")))
        self.ecosystem_cluster_max = max(0, int(os.getenv("ECOSYSTEM_CLUSTER_MAX", "3")))
        self.event_similarity_enabled = os.getenv("EVENT_SIMILARITY", "1").strip().lower() not in {"0", "false", "no"}
        self.event_similarity_candidates = max(1, int(os.getenv("EVENT_SIMILARITY_CANDIDATES", "20")))
        self.uses_web_search = bool(openai_client.web_search_tool)

    def resolve_canonical_event(
        self,
        event: str,
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> str:
        """Map a new event prompt to an essentially-identical previous event when one exists.

        Cache keys hash the event string, so substituting the canonical phrasing lets a
        paraphrased/translated prompt reuse the entire cached pipeline for that event.
        """
        event = event.strip()
        if not event or not self.event_similarity_enabled:
            return event
        entries = load_event_registry()
        normalized = " ".join(event.casefold().split())
        for entry in entries:
            if " ".join(str(entry["event"]).casefold().split()) == normalized:
                return str(entry["event"])
        candidates = [str(entry["event"]) for entry in entries][-self.event_similarity_candidates :]
        if candidates:
            try:
                match = self.openai_client.match_equivalent_event(
                    new_event=event,
                    candidate_events=candidates,
                    monitor_callback=monitor_callback,
                    cancel_event=cancel_event,
                )
                if 0 <= match.match_index < len(candidates):
                    canonical = candidates[match.match_index]
                    if monitor_callback:
                        monitor_callback(
                            f"[event-match] Prompt is equivalent to a previous event; reusing its cache.\n"
                            f"[event-match]   new      : {event}\n"
                            f"[event-match]   canonical: {canonical}\n"
                            f"[event-match]   reason   : {match.reason}\n"
                        )
                    return canonical
            except SimulationCancelledError:
                raise
            except Exception as exc:
                if monitor_callback:
                    monitor_callback(f"[event-match] Similarity check failed, treating as new event: {exc}\n")
        append_event_registry(event)
        return event

    def discover_companies(
        self,
        event: str,
        language: str = "default",
        bypass_cache: bool = False,
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[str]:
        """Pick the 5-8 real companies most central to the event, protagonist first.

        Cached per (event, language): an uncached discovery re-rolls the company set
        on every run, and a different set misses every downstream cache in turn.
        """
        event = event.strip()
        if not event:
            raise InputValidationError("Enter an event to auto-select companies.")
        # Canonicalize first so a paraphrased prompt reuses the same company set.
        event = self.resolve_canonical_event(
            event, monitor_callback=monitor_callback, cancel_event=cancel_event
        )
        discovery_cache_path = CLASSIFICATION_CACHE_DIR / f"{cache_key('discovery', event, language)}.json"
        response = None
        if not bypass_cache:
            response = read_cache(discovery_cache_path, CompanyDiscoveryResponse, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] discovery hit={response is not None}\n")
        if response is None:
            response = self.openai_client.discover_related_companies(
                event=event,
                min_count=self.discovery_min_companies,
                max_count=self.discovery_max_companies,
                language=language,
                monitor_callback=monitor_callback,
                cancel_event=cancel_event,
            )
            write_cache(discovery_cache_path, response)
        names = self._normalize_company_names([item.name for item in response.companies])
        names = names[: self.discovery_max_companies]
        if monitor_callback:
            for item in response.companies:
                monitor_callback(f"[discovery] {item.name}: {item.reason} ({item.position})\n")
        if len(names) < 2:
            raise InputValidationError("Company discovery returned fewer than two companies.")
        return names

    def _macro_context_cached(
        self,
        language: str,
        bypass_cache: bool = False,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MacroContext:
        """Macro context through the shared cache used by every pipeline entry point."""
        path = MACRO_CONTEXT_CACHE_DIR / f"{cache_key('global_corporate_markets', language)}.json"
        cached = None if bypass_cache else read_cache(path, MacroContext, self.macro_context_ttl_hours)
        if monitor_callback:
            monitor_callback(f"[cache] macro context hit={cached is not None}\n")
        if cached is not None:
            return cached
        built = self.prompt_builder.build_macro_context(
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        write_cache(path, built)
        return built

    def _behavior_framework_cached(
        self,
        scenario_type: str,
        language: str,
        bypass_cache: bool = False,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> BehaviorFramework:
        """Behavior framework through the shared cache (same key as run_simulation)."""
        path = BEHAVIOR_FRAMEWORK_CACHE_DIR / f"{cache_key(scenario_type, language)}.json"
        cached = (
            None
            if bypass_cache
            else read_cache(path, BehaviorFramework, self.behavior_framework_ttl_hours)
        )
        if monitor_callback:
            monitor_callback(f"[cache] behavior framework hit={cached is not None}\n")
        if cached is not None:
            return cached
        built = self.prompt_builder.build_behavior_framework(
            scenario_type=scenario_type,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        write_cache(path, built)
        return built

    def _run_actor_jobs(
        self,
        jobs: list[tuple[str, Callable[..., SimulationRunResult]]],
        status: Callable[[str], None],
        check_cancel: Callable[[str], None],
        status_callback: Callable[[str], None] | None,
        monitor_callback: Callable[[str], None] | None,
        stream_api_output: bool,
    ) -> list[SimulationRunResult]:
        """Run independent actor pipelines, in parallel when allowed.

        Each job is (status label, callable accepting status_callback/
        monitor_callback/stream_api_output kwargs). Results return in
        submission order. Parallelism is bounded by
        EPERSONA_COMPANY_PARALLELISM (default 4); 1 restores the sequential
        path with the full per-step status/monitor streams.
        """
        try:
            max_workers = int(os.getenv("EPERSONA_COMPANY_PARALLELISM", "4"))
        except ValueError:
            max_workers = 4
        max_workers = max(1, min(max_workers, len(jobs) or 1))

        if max_workers == 1 or len(jobs) <= 1:
            results: list[SimulationRunResult] = []
            for label, job in jobs:
                check_cancel(f"before {label}")
                status(label)
                results.append(
                    job(
                        status_callback=status_callback,
                        monitor_callback=monitor_callback,
                        stream_api_output=stream_api_output,
                    )
                )
            return results

        status(f"Simulating {len(jobs)} actors in parallel (up to {max_workers} at a time)...")
        slots: list[SimulationRunResult | None] = [None] * len(jobs)
        progress_lock = threading.Lock()
        done_count = 0

        def run_job(index: int) -> SimulationRunResult:
            label, job = jobs[index]
            # status() also checks for cancellation, so queued jobs abort fast.
            status(label)
            # Per-step status/monitor streams stay off in parallel mode: many
            # interleaved step logs are noise. The aggregate counter below is
            # the user-facing progress signal.
            return job(status_callback=None, monitor_callback=None, stream_api_output=False)

        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="actor-sim") as pool:
            futures = {pool.submit(run_job, index): index for index in range(len(jobs))}
            for future in as_completed(futures):
                index = futures[future]
                if future.exception() is None:
                    slots[index] = future.result()
                    with progress_lock:
                        done_count += 1
                        finished = done_count
                    actor = jobs[index][0].split(": ", 1)[-1]
                    try:
                        status(f"Actor simulations: {finished}/{len(jobs)} done (latest: {actor})")
                    except SimulationCancelledError:
                        pass  # cancellation surfaces via the failed futures below

        errors = sorted(
            ((index, future.exception()) for future, index in futures.items() if future.exception() is not None),
            key=lambda pair: pair[0],
        )
        if errors:
            # Prefer a real failure over the cancellations it may have caused.
            for _, error in errors:
                if not isinstance(error, SimulationCancelledError):
                    raise error
            raise errors[0][1]
        return [result for result in slots if result is not None]

    def run_simulation(
        self,
        company_name: str,
        event: str,
        mode: str = "fast",
        language: str = "default",
        bypass_cache: bool = False,
        competitive_landscape: list[dict] | None = None,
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
        canonical_event = self.resolve_canonical_event(
            event, monitor_callback=monitor_callback, cancel_event=cancel_event
        )
        if canonical_event != event:
            status("Prompt matches a previous event; reusing its cached pipeline.")
            event = canonical_event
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

        if competitive_landscape:
            context_hash = payload_hash(
                {
                    "context_bundle": model_to_dict(context_bundle),
                    "competitive_landscape": competitive_landscape,
                }
            )
        else:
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
                competitive_landscape=competitive_landscape,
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

    def run_consensus_simulation(
        self,
        sector: str,
        stage: str,
        companies: list[str],
        event: str,
        macro_context: MacroContext,
        behavior_framework: BehaviorFramework,
        member_roles: dict[str, str] | None = None,
        bypass_cache: bool = False,
        mode: str = "fast",
        language: str = "default",
        status_callback: Callable[[str], None] | None = None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> SimulationRunResult:
        def check_cancel(stage_name: str) -> None:
            if cancel_event and cancel_event.is_set():
                if monitor_callback:
                    monitor_callback(f"\n[cancel] Stop requested at {stage_name}.\n")
                raise SimulationCancelledError("Simulation stopped by user.")

        sector_display = sector_label(sector)
        stage_display = stage_label(sector, stage) if stage != "all" else "All Stages"
        if len(companies) == 1:
            # Single-company consensus: an individual voice (e.g. a linked competitor),
            # named after the company itself so graph nodes and outlooks match it.
            company_name = companies[0]
        else:
            company_name = consensus_display_name(sector, stage, language)

        # 1. Collect cached company profiles so the consensus reflects the actual members
        company_profiles: list[dict] = []
        for member in companies:
            member_cache_path = COMPANY_PROFILE_CACHE_DIR / f"{cache_key(member, language)}.json"
            cached_profile = read_cache(member_cache_path, CompanyProfile, self.company_profile_ttl_hours)
            if cached_profile is not None:
                company_profiles.append(
                    {
                        "company_name": cached_profile.company_name,
                        "business_model": cached_profile.business_model,
                        "revenue_drivers": cached_profile.revenue_drivers,
                        "major_customers": cached_profile.major_customers,
                        "supply_chain_dependencies": cached_profile.supply_chain_dependencies,
                        "strategic_priorities": cached_profile.strategic_priorities,
                        "market_position": cached_profile.market_position,
                        "market_share_estimate": cached_profile.market_share_estimate,
                        "pricing_power": cached_profile.pricing_power,
                        "supply_chain_leverage": cached_profile.supply_chain_leverage,
                    }
                )
        if monitor_callback:
            monitor_callback(
                f"[consensus] cached profiles available for {len(company_profiles)}/{len(companies)} members.\n"
            )

        # 2. Generate consensus simulation response from LLM (cached on stable inputs)
        consensus_hash = payload_hash(
            {
                "macro_context": model_to_dict(macro_context),
                "behavior_framework": model_to_dict(behavior_framework),
                "company_profiles": company_profiles,
                "member_roles": member_roles or {},
            }
        )
        consensus_cache_path = CONSENSUS_CACHE_DIR / (
            f"{cache_key(sector, stage, '|'.join(sorted(companies)), event, mode, language, consensus_hash)}.json"
        )
        consensus_response = None
        if not bypass_cache:
            consensus_response = read_cache(consensus_cache_path, SimulationResponse, self.cache_ttl_hours)
            if monitor_callback:
                monitor_callback(f"[cache] consensus hit={consensus_response is not None}\n")
        check_cancel("before consensus simulation")
        if consensus_response is None:
            consensus_response = self.openai_client.generate_consensus_simulation(
                sector=sector,
                stage=stage,
                companies=companies,
                event=event,
                macro_context=macro_context,
                behavior_framework=behavior_framework,
                sector_display=sector_display,
                stage_display=stage_display,
                company_profiles=company_profiles,
                member_roles=member_roles,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            # Force the actor name so graph nodes and outlooks always match it.
            consensus_response = consensus_response.model_copy(update={"company": company_name})
            write_cache(consensus_cache_path, consensus_response)
        check_cancel("after consensus simulation")

        # 3. Build synthetic context bundle
        profile = CompanyProfile(
            company_name=company_name,
            business_model=(
                f"Consensus profile for the {stage_display} stage of {sector_display}: "
                f"{', '.join(companies)}."
            ),
            revenue_drivers=[f"Aggregate demand in {sector_display}"],
            major_products=[f"Products of {', '.join(companies)}"],
            major_customers=["Market customers"],
            supply_chain_dependencies=["Upstream dependencies"],
            financial_signals=["Aggregate sector trends"],
            strategic_priorities=[f"Defend market share in {sector_display}"],
            risks=["Market risks"]
        )
        
        event_ctx = EventContext(
            company_name=company_name,
            event_summary=f"Consensus impact on {company_name} due to {event}",
            affected_segments=["All segments"],
            pressure_points=[pt.name for pt in consensus_response.pressure_points],
            likely_constraints=["Supply and capacity limits"]
        )
        
        context_bundle = ContextBundle(
            company_name=company_name,
            event=event,
            macro_context=macro_context,
            behavior_framework=behavior_framework,
            company_profile=profile,
            event_context=event_ctx,
        )
        
        prompt_bundle = PromptBundle.from_context_bundle(context_bundle)
        markdown_report = self.formatter.to_markdown(consensus_response, context_bundle)
        
        return SimulationRunResult(
            context_bundle=context_bundle,
            prompt_bundle=prompt_bundle,
            simulation=consensus_response,
            markdown_report=markdown_report,
            evidence_quality=evaluate_context_bundle_quality(context_bundle),
            cache_hit=False,
        )

    def run_multi_company_comparison(
        self,
        company_names: list[str],
        event: str,
        mode: str = "fast",
        language: str = "default",
        bypass_cache: bool = False,
        round_count: int | None = None,
        competitor_link_max: int | None = None,
        ecosystem_cluster_max: int | None = None,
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

        canonical_event = self.resolve_canonical_event(
            event, monitor_callback=monitor_callback, cancel_event=cancel_event
        )
        if canonical_event != event:
            status("Prompt matches a previous event; reusing its cached pipeline.")
            event = canonical_event

        status(f"Multi-company comparison: analyzing {len(companies)} companies with hierarchical clustering...")
        # Get dynamic classifications from LLM (cached: classification free-text feeds
        # downstream hashes, so reuse keeps the whole pipeline cache-stable)
        status("Clustering companies by sector and stage...")
        classification_cache_path = CLASSIFICATION_CACHE_DIR / (
            f"{cache_key('|'.join(sorted(companies)), event, language)}.json"
        )
        classification_resp = None
        if not bypass_cache:
            classification_resp = read_cache(
                classification_cache_path, ClusterClassificationResponse, self.cache_ttl_hours
            )
            if monitor_callback:
                monitor_callback(f"[cache] classification hit={classification_resp is not None}\n")
        if classification_resp is not None:
            # normalize_schema_keys mangles company-name dict keys on cache read
            # ("SK hynix" -> "sk_hynix"), which silently degraded every company to the
            # general/core fallback and broke the downstream cache chain. Remap to the
            # requested names.
            classifications = self._remap_classification_keys(companies, classification_resp.classifications)
        else:
            try:
                classification_resp = self.openai_client.categorize_companies_into_clusters(
                    companies, event, mode=mode, monitor_callback=monitor_callback, cancel_event=cancel_event
                )
                classifications = self._remap_classification_keys(companies, classification_resp.classifications)
                write_cache(classification_cache_path, classification_resp)
            except Exception as exc:
                if monitor_callback:
                    monitor_callback(f"[clustering] Dynamic clustering failed, falling back to default classification: {exc}\n")
                # Fallback if classification fails
                classifications = {
                    c: CompanyClassification(sector="general", stage="core")
                    for c in companies
                }

        # Every selected (or auto-selected) company speaks with its own voice: it is
        # ALWAYS an individual agent, never merged into a cluster consensus. Consensus
        # is reserved for auto-linked entities around them (key competitors below).
        selected_keys = {c.casefold() for c in companies}

        # Auto-link the key competitors of the selected companies. Each linked
        # competitor joins the simulation as its own single-company consensus actor.
        competitors: list = []
        # Per-run depth overrides (UI presets); env values remain the defaults.
        effective_competitor_max = (
            self.competitor_link_max if competitor_link_max is None else max(0, competitor_link_max)
        )
        effective_cluster_max = (
            self.ecosystem_cluster_max if ecosystem_cluster_max is None else max(0, ecosystem_cluster_max)
        )
        if effective_competitor_max > 0:
            competitor_cache_path = CLASSIFICATION_CACHE_DIR / (
                f"{cache_key('competitors', '|'.join(sorted(companies)), event, language)}.json"
            )
            competitor_resp = None
            if not bypass_cache:
                competitor_resp = read_cache(
                    competitor_cache_path, CompetitorLinkResponse, self.cache_ttl_hours
                )
                if monitor_callback:
                    monitor_callback(f"[cache] competitor links hit={competitor_resp is not None}\n")
            if competitor_resp is None:
                try:
                    status("Linking key competitors of the selected companies...")
                    competitor_resp = self.openai_client.discover_key_competitors(
                        companies=companies,
                        classifications_payload={
                            name: {
                                "sector": cls.sector,
                                "stage": cls.stage,
                                "industry": cls.industry,
                            }
                            for name, cls in classifications.items()
                        },
                        event=event,
                        per_company_max=self.competitor_link_per_company,
                        max_total=effective_competitor_max,
                        language=language,
                        monitor_callback=monitor_callback,
                        cancel_event=cancel_event,
                    )
                    write_cache(competitor_cache_path, competitor_resp)
                except SimulationCancelledError:
                    raise
                except Exception as exc:
                    if monitor_callback:
                        monitor_callback(f"[competitors] Competitor linking failed, continuing without: {exc}\n")
                    competitor_resp = CompetitorLinkResponse(competitors=[])
            seen_competitors: set[str] = set()
            for item in competitor_resp.competitors:
                key = item.name.casefold()
                if key in selected_keys or key in seen_competitors:
                    continue
                seen_competitors.add(key)
                competitors.append(item)
                if len(competitors) >= effective_competitor_max:
                    break
            if monitor_callback:
                for item in competitors:
                    monitor_callback(
                        f"[competitors] {item.name} (vs {item.competes_with}, {item.sector}/{item.stage}): {item.reason}\n"
                    )

        # Auto-map adjacent-sector ecosystem clusters (e.g. power utilities and datacenter
        # construction for an AI infrastructure event). Each joins the simulation as a
        # sector-level consensus actor so cross-sector signals flow into the rounds.
        actor_names_so_far = companies + [item.name for item in competitors]
        ecosystem_clusters: list = []
        if effective_cluster_max > 0:
            ecosystem_cache_path = CLASSIFICATION_CACHE_DIR / (
                f"{cache_key('ecosystem', '|'.join(sorted(companies)), event, language)}.json"
            )
            ecosystem_resp = None
            if not bypass_cache:
                ecosystem_resp = read_cache(
                    ecosystem_cache_path, EcosystemClusterResponse, self.cache_ttl_hours
                )
                if monitor_callback:
                    monitor_callback(f"[cache] ecosystem clusters hit={ecosystem_resp is not None}\n")
            if ecosystem_resp is None:
                try:
                    status("Mapping adjacent sectors affected by the event...")
                    ecosystem_resp = self.openai_client.discover_ecosystem_clusters(
                        event=event,
                        existing_actors=actor_names_so_far,
                        max_clusters=effective_cluster_max,
                        language=language,
                        monitor_callback=monitor_callback,
                        cancel_event=cancel_event,
                    )
                    write_cache(ecosystem_cache_path, ecosystem_resp)
                except SimulationCancelledError:
                    raise
                except Exception as exc:
                    if monitor_callback:
                        monitor_callback(f"[ecosystem] Ecosystem mapping failed, continuing without: {exc}\n")
                    ecosystem_resp = EcosystemClusterResponse(clusters=[])
            existing_keys = {name.casefold() for name in actor_names_so_far}
            for cluster in ecosystem_resp.clusters:
                members = [m for m in cluster.companies if m.casefold() not in existing_keys]
                if not members:
                    continue
                ecosystem_clusters.append((cluster, members))
                if len(ecosystem_clusters) >= effective_cluster_max:
                    break
            if monitor_callback:
                for cluster, members in ecosystem_clusters:
                    monitor_callback(
                        f"[ecosystem] {cluster.sector}/{cluster.stage} via {', '.join(members)}: {cluster.reason}\n"
                    )

        # Competitive landscape: public information about the other participants.
        # Individual simulations receive this so each company plans against known
        # rivals (best-response reasoning) without seeing anyone's private strategy.
        def landscape_for(exclude_company: str) -> list[dict]:
            entries: list[dict] = []
            for member in companies:
                if member == exclude_company:
                    continue
                m_class = classifications.get(member) or CompanyClassification(sector="general", stage="core")
                entry = {
                    "participant": member,
                    "sector": sector_label(m_class.sector),
                    "value_chain_stage": stage_label(m_class.sector, m_class.stage),
                    "industry": m_class.industry,
                    "role": m_class.role,
                }
                if m_class.secondary:
                    entry["also_active_in"] = [
                        f"{stage_label(extra.sector, extra.stage)} ({extra.industry or extra.role})"
                        for extra in m_class.secondary
                    ]
                entries.append(entry)
            for item in competitors:
                if item.name == exclude_company:
                    continue
                entries.append(
                    {
                        "participant": item.name,
                        "sector": sector_label(item.sector),
                        "value_chain_stage": stage_label(item.sector, item.stage),
                        "industry": "",
                        "role": f"Key competitor of {item.competes_with}. {item.reason}".strip(),
                    }
                )
            for cluster, members in ecosystem_clusters:
                entries.append(
                    {
                        "participant": f"{sector_label(cluster.sector)} — {stage_label(cluster.sector, cluster.stage)} cluster",
                        "sector": sector_label(cluster.sector),
                        "value_chain_stage": stage_label(cluster.sector, cluster.stage),
                        "industry": ", ".join(members),
                        "role": cluster.reason,
                    }
                )
            return entries

        # Build macro context and behavior framework first (needed for consensus).
        # These MUST go through the same cache run_simulation uses: their text is
        # hashed into every consensus cache key, so regenerating them here made
        # each consensus actor re-simulate on every run (plus a wasted web search).
        scenario_type = self._scenario_type(event)
        macro_context = self._macro_context_cached(
            language=language,
            bypass_cache=bypass_cache,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        behavior_framework = self._behavior_framework_cached(
            scenario_type=scenario_type,
            language=language,
            bypass_cache=bypass_cache,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

        # Every actor — selected company (1), ecosystem cluster (2), linked
        # competitor (3) — is an independent research+simulation pipeline, so
        # they all go through one bounded pool (_run_actor_jobs). Result order
        # stays: companies first, then clusters, then competitors.
        actor_jobs: list[tuple[str, Callable[..., SimulationRunResult]]] = []

        # 1. Every selected company is an individual agent with its own research and voice.
        for company_name in companies:
            actor_jobs.append(
                (
                    f"Simulating selected company: {company_name}",
                    partial(
                        self.run_simulation,
                        company_name=company_name,
                        event=event,
                        mode=mode,
                        language=language,
                        bypass_cache=bypass_cache,
                        competitive_landscape=landscape_for(company_name),
                        cancel_event=cancel_event,
                    ),
                )
            )

        # 2. Each ecosystem cluster joins as a sector-level consensus actor so
        #    cross-sector messages (power, construction, cloud, ...) reach the rounds.
        for cluster, members in ecosystem_clusters:
            actor_jobs.append(
                (
                    f"Simulating adjacent-sector cluster: {cluster.sector} ({cluster.stage})",
                    partial(
                        self.run_consensus_simulation,
                        sector=cluster.sector,
                        stage=cluster.stage,
                        companies=members,
                        event=event,
                        macro_context=macro_context,
                        behavior_framework=behavior_framework,
                        member_roles={member: cluster.reason for member in members} if cluster.reason else None,
                        bypass_cache=bypass_cache,
                        mode=mode,
                        language=language,
                        cancel_event=cancel_event,
                    ),
                )
            )

        # 3. Each auto-linked competitor joins as a single-company consensus actor:
        #    an individual voice derived from its (cached) profile — no web research.
        for item in competitors:
            actor_jobs.append(
                (
                    f"Simulating linked competitor: {item.name}",
                    partial(
                        self.run_consensus_simulation,
                        sector=item.sector,
                        stage=item.stage,
                        companies=[item.name],
                        event=event,
                        macro_context=macro_context,
                        behavior_framework=behavior_framework,
                        member_roles={
                            item.name: f"Key competitor of {item.competes_with}. {item.reason}".strip()
                        },
                        bypass_cache=bypass_cache,
                        mode=mode,
                        language=language,
                        cancel_event=cancel_event,
                    ),
                )
            )

        company_results: list[SimulationRunResult] = self._run_actor_jobs(
            actor_jobs,
            status=status,
            check_cancel=check_cancel,
            status_callback=status_callback,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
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
        # Prompts receive compact per-actor highlights; hashes keep the full bundles.
        compact_prompt_payload = [self._compact_company_prompt_payload(result) for result in company_results]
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
            comparison = self.comparator.compare(
                event=event,
                company_payloads=compact_prompt_payload,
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
                company_payloads=compact_prompt_payload,
                comparison=comparison,
                mode=mode,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            write_cache(interaction_cache_path, interaction_graph)

        # Deterministically annotate cluster/consensus nodes with the representative
        # companies behind them, so the UI can surface who a sector cluster stands for.
        cluster_members_by_actor: dict[str, list[str]] = {}
        for cluster, members in ecosystem_clusters:
            display = consensus_display_name(cluster.sector, cluster.stage, language)
            cluster_members_by_actor[display] = members

        def _token(value: str) -> str:
            return "".join(ch for ch in value.casefold() if ch.isalnum())

        for node in interaction_graph.nodes:
            if node.members:
                continue
            node_token = _token(node.label) or _token(node.id)
            for actor_name, members in cluster_members_by_actor.items():
                actor_token = _token(actor_name)
                if node_token and (
                    actor_token == node_token
                    or (len(node_token) > 8 and node_token in actor_token)
                    or (len(actor_token) > 8 and actor_token in node_token)
                ):
                    node.members = members
                    break

        effective_round_count = max(1, round_count) if round_count else getattr(self.comparator, "round_count", 5)
        round_hash = payload_hash(
            {
                "contract_version": ROUND_SIMULATION_CONTRACT_VERSION,
                "company_payloads": combined_payload,
                "comparison": model_to_dict(comparison),
                "interaction_graph": model_to_dict(interaction_graph),
                "round_count": effective_round_count,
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
                company_payloads=compact_prompt_payload,
                comparison=comparison,
                interaction_graph=interaction_graph,
                selected_companies=companies,
                mode=mode,
                language=language,
                round_count=effective_round_count,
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
            round_simulation_markdown=self.formatter.round_simulation_to_markdown(round_simulation, language=language),
            scenario_branches=scenario_branches,
            scenario_branches_markdown=self.formatter.scenario_branches_to_markdown(scenario_branches),
            evidence_quality=combine_quality_reports([result.evidence_quality for result in company_results]),
            cache_hit=cache_hit,
        )

    @staticmethod
    def _remap_classification_keys(
        companies: list[str], classifications: dict[str, "CompanyClassification"]
    ) -> dict[str, "CompanyClassification"]:
        """Match classification entries back to the requested company names.

        Keys may arrive mangled from cache reads ("SK hynix" -> "sk_hynix"); compare on
        an alphanumeric token so both original and mangled forms resolve.
        """

        def token(value: str) -> str:
            return "".join(ch for ch in value.casefold() if ch.isalnum())

        by_token = {token(key): value for key, value in classifications.items()}
        remapped = {}
        for company in companies:
            match = classifications.get(company) or by_token.get(token(company))
            if match is not None:
                remapped[company] = match
        return remapped

    @staticmethod
    def _compact_profile_payload(profile: CompanyProfile) -> dict[str, Any]:
        return {
            "company_name": profile.company_name,
            "business_model": profile.business_model,
            "revenue_drivers": profile.revenue_drivers,
            "major_products": profile.major_products,
            "major_customers": profile.major_customers,
            "supply_chain_dependencies": profile.supply_chain_dependencies,
            "financial_signals": profile.financial_signals,
            "strategic_priorities": profile.strategic_priorities,
            "risks": profile.risks,
            "market_position": profile.market_position,
            "market_share_estimate": profile.market_share_estimate,
            "pricing_power": profile.pricing_power,
            "supply_chain_leverage": profile.supply_chain_leverage,
        }

    @staticmethod
    def _compact_company_prompt_payload(result: SimulationRunResult) -> dict[str, Any]:
        """Compact per-company payload for multi-actor synthesis prompts.

        The full context bundle repeats the identical macro context and behavior framework
        for every actor and carries evidence source URLs; with auto-selected companies,
        competitors, and ecosystem clusters the actor count multiplies that duplication.
        The simulations already internalized that context, so downstream synthesis stages
        get highlights only. The nested "context_bundle" shape is preserved (minus the
        shared/expensive parts) so actor-briefing readers keep working unchanged. Cache
        hashes keep using the full bundles for identity.
        """
        bundle = result.context_bundle
        event_context = bundle.event_context
        return {
            "company": result.simulation.company,
            "context_bundle": {
                "company_name": bundle.company_name,
                "company_profile": AppController._compact_profile_payload(bundle.company_profile),
                "event_context": {
                    "event_summary": event_context.event_summary,
                    "affected_segments": event_context.affected_segments,
                    "pressure_points": event_context.pressure_points,
                    "likely_constraints": event_context.likely_constraints,
                    "unknowns": event_context.unknowns,
                    "evidence_claims": [item.claim for item in event_context.evidence_summary[:6]],
                },
            },
            "simulation": model_to_dict(result.simulation),
        }

    @staticmethod
    def _company_core_key(name: str) -> str:
        """Alphanumeric key with trailing legal-entity words stripped, so
        "SK Hynix Inc." and "SK hynix" collapse to the same key."""
        words = re.findall(r"[A-Za-z0-9]+", name.casefold())
        while words and words[-1] in _COMPANY_LEGAL_SUFFIXES:
            words.pop()
        return "".join(words)

    @staticmethod
    def _company_acronym(name: str) -> str:
        """Initials of a multi-word name's significant words, e.g. "TSMC" for
        "Taiwan Semiconductor Manufacturing Company"."""
        words = [
            word for word in re.findall(r"[A-Za-z]+", name)
            if word.casefold() not in _COMPANY_ACRONYM_STOPWORDS
        ]
        return "".join(word[0] for word in words).upper()

    @staticmethod
    def _same_company(a: str, b: str) -> bool:
        if a.casefold() == b.casefold():
            return True
        core = AppController._company_core_key(a)
        if core and core == AppController._company_core_key(b):
            return True
        # Acronym vs. its own spelled-out legal name, checked in both
        # directions — company discovery sometimes returns both forms of the
        # same real company (e.g. "TSMC" and "Taiwan Semiconductor
        # Manufacturing Company") as if they were two different actors.
        for short, long in ((a, b), (b, a)):
            letters = re.sub(r"[^A-Za-z]", "", short)
            if 2 <= len(letters) <= 6 and letters.isupper() and AppController._company_acronym(long) == letters:
                return True
        return False

    @staticmethod
    def _normalize_company_names(company_names: list[str]) -> list[str]:
        companies: list[str] = []
        for company in company_names:
            normalized = company.strip()
            if not normalized:
                continue
            if any(AppController._same_company(normalized, existing) for existing in companies):
                continue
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
