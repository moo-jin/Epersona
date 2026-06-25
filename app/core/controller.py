from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

from app.core.formatter import Formatter
from app.core.prompt_builder import PromptBuilder
from app.core.schemas import PromptBundle, SimulationResponse, SimulationRunResult
from app.core.simulator import Simulator
from app.utils.errors import InputValidationError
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
    ) -> None:
        load_dotenv()
        ensure_app_dirs()
        self.prompt_builder = prompt_builder or PromptBuilder()
        self.simulator = simulator or Simulator()
        self.formatter = formatter or Formatter()
        self.cache_ttl_hours = int(os.getenv("CACHE_TTL_HOURS", "24"))

    def run_simulation(
        self,
        company_name: str,
        event: str,
        mode: str = "fast",
        language: str = "default",
        bypass_cache: bool = False,
        status_callback: Callable[[str], None] | None = None,
    ) -> SimulationRunResult:
        def status(message: str) -> None:
            if status_callback:
                status_callback(message)

        company_name = company_name.strip()
        event = event.strip()
        if not company_name or not event:
            raise InputValidationError("Enter both company name and event.")

        status("Step 0/2: checking local cache...")
        key = cache_key(company_name, event, mode, language)
        prompt_cache_path = PROMPT_CACHE_DIR / f"{key}.json"
        simulation_cache_path = SIMULATION_CACHE_DIR / f"{key}.json"

        prompt_bundle = None
        simulation = None
        cache_hit = False

        if not bypass_cache:
            prompt_bundle = read_cache(prompt_cache_path, PromptBundle, self.cache_ttl_hours)
            simulation = read_cache(simulation_cache_path, SimulationResponse, self.cache_ttl_hours)
            cache_hit = simulation is not None

        if prompt_bundle is None:
            status("Step 1/2: researching company and event with OpenAI web search...")
            prompt_bundle = self.prompt_builder.build(company_name, event, language=language)
            write_cache(prompt_cache_path, prompt_bundle)
        else:
            status("Step 1/2: loaded prompt bundle from cache.")

        if simulation is None:
            status("Step 2/2: generating structured corporate response...")
            simulation = self.simulator.simulate(
                company_name=company_name,
                event=event,
                prompt_bundle=prompt_bundle,
                mode=mode,
                language=language,
            )
            write_cache(simulation_cache_path, simulation)
        else:
            status("Step 2/2: loaded simulation from cache.")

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
