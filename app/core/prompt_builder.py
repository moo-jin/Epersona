from __future__ import annotations

from app.core.schemas import PromptBundle
from app.services.openai_client import OpenAIClient


class PromptBuilder:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()

    def build(self, company_name: str, event: str, language: str = "default") -> PromptBundle:
        return self.openai_client.build_prompt_bundle_with_search(
            company_name=company_name,
            event=event,
            language=language,
        )
