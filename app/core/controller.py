from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

from app.core.formatter import Formatter
from app.core.prompt_builder import PromptBuilder
from app.core.schemas import PromptBundle, SimulationResponse, SimulationRunResult
from app.core.simulator import Simulator
from app.services.openai_client import OpenAIClient
from app.utils.errors import InputValidationError, SimulationCancelledError
from app.utils.file_utils import (
    PROMPT_CACHE_DIR,
    SIMULATION_CACHE_DIR,
    cache_key,
    default_output_path,
    ensure_app_dirs,
    model_to_dict,
    read_cache,
    write_cache,
    write_json,
)


class AppController:
    def __init__(
        self,
        prompt_builder: PromptBuilder | None = None,
        simulator: Simulator | None = None,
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
        self.formatter = formatter or Formatter()
        self.cache_ttl_hours = int(os.getenv("CACHE_TTL_HOURS", "24"))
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
        status("Step 0/2: checking local cache...")
        key = cache_key(company_name, event, mode, language)
        prompt_cache_path = PROMPT_CACHE_DIR / f"{key}.json"
        simulation_cache_path = SIMULATION_CACHE_DIR / f"{key}.json"
        if monitor_callback:
            monitor_callback(f"[cache] key={key}\n")
            monitor_callback(f"[cache] prompt_bundle={prompt_cache_path}\n")
            monitor_callback(f"[cache] simulation={simulation_cache_path}\n")

        prompt_bundle = None
        simulation = None
        cache_hit = False

        if not bypass_cache:
            prompt_bundle = read_cache(prompt_cache_path, PromptBundle, self.cache_ttl_hours)
            simulation = read_cache(simulation_cache_path, SimulationResponse, self.cache_ttl_hours)
            cache_hit = simulation is not None
            if monitor_callback:
                monitor_callback(f"[cache] prompt bundle hit={prompt_bundle is not None}\n")
                monitor_callback(f"[cache] simulation hit={simulation is not None}\n")
        elif monitor_callback:
            monitor_callback("[cache] bypass enabled; cache will not be read.\n")

        check_cancel("after cache check")
        if prompt_bundle is None:
            research_mode = "with OpenAI web search" if self.uses_web_search else "without web search"
            status(f"Step 1/2: researching company and event {research_mode}...")
            prompt_bundle = self.prompt_builder.build(
                company_name,
                event,
                language=language,
                monitor_callback=monitor_callback,
                stream_api_output=stream_api_output,
                cancel_event=cancel_event,
            )
            check_cancel("after prompt builder")
            if monitor_callback:
                monitor_callback("[cache] writing prompt bundle cache.\n")
            write_cache(prompt_cache_path, prompt_bundle)
        else:
            status("Step 1/2: loaded prompt bundle from cache.")

        check_cancel("before simulation")
        if simulation is None:
            status("Step 2/2: generating structured corporate response...")
            simulation = self.simulator.simulate(
                company_name=company_name,
                event=event,
                prompt_bundle=prompt_bundle,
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
            status("Step 2/2: loaded simulation from cache.")

        check_cancel("before formatting")
        status("Formatting report...")
        markdown_report = self.formatter.to_markdown(simulation, prompt_bundle)
        return SimulationRunResult(
            prompt_bundle=prompt_bundle,
            simulation=simulation,
            markdown_report=markdown_report,
            cache_hit=cache_hit,
        )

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
                "prompt_bundle": model_to_dict(result.prompt_bundle),
                "simulation": model_to_dict(result.simulation),
                "cache_hit": result.cache_hit,
            },
        )
        return target

    def save_prompt_bundle(self, result: SimulationRunResult, path: Path | None = None) -> Path:
        target = path or default_output_path(f"{result.prompt_bundle.company_name}_prompt_bundle", "json")
        write_json(target, model_to_dict(result.prompt_bundle))
        return target
