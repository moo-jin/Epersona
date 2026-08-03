from __future__ import annotations

import threading
from typing import Callable

from app.core.schemas import BehaviorFramework, CompanyProfile, EventContext, MacroContext
from app.services.openai_client import OpenAIClient


class PromptBuilder:
    def __init__(self, openai_client: OpenAIClient | None = None) -> None:
        self.openai_client = openai_client or OpenAIClient()

    def build_macro_context(
        self,
        scope: str = "global corporate and technology markets",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MacroContext:
        return self.openai_client.build_macro_context(
            scope=scope,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def build_behavior_framework(
        self,
        scenario_type: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> BehaviorFramework:
        return self.openai_client.build_behavior_framework(
            scenario_type=scenario_type,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )

    def build_company_profile(
        self,
        company_name: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
        prior_knowledge: str = "",
    ) -> CompanyProfile:
        return self.openai_client.build_company_profile(
            company_name=company_name,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
            prior_knowledge=prior_knowledge,
        )

    def build_event_context(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventContext:
        return self.openai_client.build_event_context(
            company_name=company_name,
            event=event,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
