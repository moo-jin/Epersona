from __future__ import annotations

import threading
from typing import Callable

from app.core.schemas import PromptBundle
from app.services.openai_client import OpenAIClient


class PromptBuilder:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()

    def build(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> PromptBundle:
        return self.openai_client.build_prompt_bundle_with_search(
            company_name=company_name,
            event=event,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
