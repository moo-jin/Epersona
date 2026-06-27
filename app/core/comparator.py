from __future__ import annotations

import threading
from typing import Callable

from app.core.schemas import MultiCompanyComparison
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
