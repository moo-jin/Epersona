from __future__ import annotations

from app.core.schemas import PromptBundle, SimulationResponse
from app.services.openai_client import OpenAIClient


class Simulator:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()

    def simulate(
        self,
        company_name: str,
        event: str,
        prompt_bundle: PromptBundle,
        mode: str = "fast",
        language: str = "default",
    ) -> SimulationResponse:
        return self.openai_client.generate_simulation_response(
            company_name=company_name,
            event=event,
            prompt_bundle=prompt_bundle,
            mode=mode,
            language=language,
        )
