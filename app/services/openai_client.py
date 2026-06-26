from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Callable

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from app.core.schemas import PromptBundle, SimulationResponse
from app.utils.errors import MissingApiKeyError, OpenAIServiceError, SimulationCancelledError


PROMPT_BUILDER_SYSTEM_INSTRUCTION = """
You are a prompt-building research agent for a corporate strategy simulation system.

Your task is to search for current and relevant information about the company and event,
then build a compact prompt bundle for a downstream corporate response simulator.

Do not generate the final corporate response.
Only build the prompt bundle.

Focus on:
- global market situation
- general corporate response principles
- company-specific business model
- supply chain dependencies
- customers
- constraints
- strategic priorities
- event-specific pressure points
- uncertainties

Keep the result compact and evidence-oriented.
""".strip()


SIMULATION_SYSTEM_INSTRUCTION = """
You are a corporate strategy simulation engine.

Your task is not to predict the future with certainty.
Your task is to infer plausible strategic responses from the company's business model,
incentives, constraints, dependencies, and the provided evidence.

Rules:
1. Use only the provided prompt bundle and clearly marked assumptions.
2. Separate immediate response, medium-term strategy, and long-term strategy.
3. Identify pressure points, trade-offs, and second-order effects.
4. Do not anthropomorphize the company.
5. Do not claim certainty.
6. Include unknowns and confidence.
7. Output valid structured JSON only.
""".strip()


class OpenAIClient:
    def __init__(
        self,
        default_model: str | None = None,
        high_quality_model: str | None = None,
        web_search_tool: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        load_dotenv()
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.default_model = default_model or os.getenv("DEFAULT_MODEL", "gpt-5.4-mini")
        self.high_quality_model = high_quality_model or os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5")
        self.web_search_tool = os.getenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview") if web_search_tool is None else web_search_tool
        self.timeout_seconds = timeout_seconds or float(os.getenv("OPENAI_TIMEOUT_SECONDS", "120"))
        self._client = None

    @property
    def client(self) -> Any:
        if not self.api_key:
            raise MissingApiKeyError("OPENAI_API_KEY is not configured. Add it to your .env file.")

        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise OpenAIServiceError("The openai package is not installed. Run pip install -r requirements.txt.") from exc
            self._client = OpenAI(api_key=self.api_key, timeout=self.timeout_seconds)
        return self._client

    def build_prompt_bundle_with_search(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> PromptBundle:
        self._check_cancel(cancel_event, monitor_callback, "prompt builder start")
        self._emit(monitor_callback, "[prompt-builder 1/6] Normalizing company/event input.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "research_items": [
                "core business",
                "major products",
                "major customers",
                "supply-chain dependencies",
                "business segments affected by the event",
                "policy and regulatory constraints",
                "general corporate response logic",
                "recent market situation",
                "uncertainties that are not verified",
            ],
        }
        self._emit(monitor_callback, "[prompt-builder 2/6] Building research checklist.\n")
        for item in user_payload["research_items"]:
            self._emit(monitor_callback, f"  - {item}\n")
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[prompt-builder 3/6] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[prompt-builder 4/6] Preparing PromptBundle JSON schema.\n")
        self._emit(monitor_callback, "[prompt-builder 5/6] Sending request to OpenAI.\n")
        self._check_cancel(cancel_event, monitor_callback, "before prompt builder API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=PromptBundle,
            schema_name="prompt_bundle",
            messages=[
                {"role": "system", "content": PROMPT_BUILDER_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[prompt-builder 6/6] Prompt bundle validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_simulation_response(
        self,
        company_name: str,
        event: str,
        prompt_bundle: PromptBundle,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> SimulationResponse:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._check_cancel(cancel_event, monitor_callback, "simulation start")
        self._emit(monitor_callback, "\n[simulator 1/5] Preparing simulation request.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "system_prompt_bundle": prompt_bundle.model_dump(mode="json"),
        }
        self._emit(monitor_callback, "[simulator 2/5] Injecting prompt bundle into simulator input.\n")
        self._emit(monitor_callback, f"[simulator 3/5] Selected model: {model}.\n")
        self._emit(monitor_callback, "[simulator 4/5] Sending structured simulation request.\n")
        self._check_cancel(cancel_event, monitor_callback, "before simulation API request")
        return self._structured_response(
            model=model,
            schema_model=SimulationResponse,
            schema_name="simulation_response",
            messages=[
                {"role": "system", "content": SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[simulator 5/5] Simulation JSON validated and ready.\n",
            cancel_event=cancel_event,
        )

    def _structured_response(
        self,
        model: str,
        schema_model: type[BaseModel],
        schema_name: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, str]] | None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        completion_label: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                self._check_cancel(cancel_event, monitor_callback, f"before {schema_name} request")
                self._emit(
                    monitor_callback,
                    f"\n[API] {schema_name} request started. model={model}, timeout={self.timeout_seconds:.0f}s, stream={stream_api_output}\n",
                )
                request_payload = {
                    "model": model,
                    "input": messages,
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": schema_name,
                            "schema": schema_model.model_json_schema(),
                            "strict": False,
                        }
                    },
                }
                if tools:
                    request_payload["tools"] = tools
                if stream_api_output:
                    response = self._stream_response(request_payload, monitor_callback, cancel_event)
                else:
                    response = self.client.responses.create(**request_payload)
                self._check_cancel(cancel_event, monitor_callback, f"after {schema_name} response")
                raw_text = self._extract_text(response)
                self._emit(monitor_callback, f"\n[API] {schema_name} raw output received ({len(raw_text)} chars).\n")
                if not stream_api_output:
                    self._emit(monitor_callback, "[API raw output]\n")
                    self._emit(monitor_callback, raw_text)
                    self._emit(monitor_callback, "\n[/API raw output]\n")
                payload = self._parse_json(raw_text)
                validated = schema_model.model_validate(payload)
                self._emit(monitor_callback, f"[API] {schema_name} schema validation passed.\n")
                if completion_label:
                    self._emit(monitor_callback, completion_label)
                return validated
            except (ValidationError, json.JSONDecodeError, OpenAIServiceError) as exc:
                last_error = exc
                self._emit(monitor_callback, f"\n[API] {schema_name} validation/parsing failed: {exc}\n")
                if attempt == 0:
                    self._emit(monitor_callback, f"[API] Retrying {schema_name} once...\n")
                    time.sleep(0.5)
                    continue
                break
            except SimulationCancelledError:
                raise
            except Exception as exc:
                last_error = exc
                if "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
                    raise OpenAIServiceError(
                        f"OpenAI request timed out after {self.timeout_seconds:.0f} seconds. "
                        "Try Fast mode, a shorter event description, or run again later."
                    ) from exc
                self._emit(monitor_callback, f"\n[API] {schema_name} request failed: {exc}\n")
                if attempt == 0:
                    self._emit(monitor_callback, f"[API] Retrying {schema_name} once...\n")
                    time.sleep(0.5)
                    continue
                break

        raise OpenAIServiceError(f"OpenAI response failed validation: {last_error}") from last_error

    def _stream_response(
        self,
        request_payload: dict[str, Any],
        monitor_callback: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
    ) -> Any:
        try:
            with self.client.responses.stream(**request_payload) as stream:
                for event in stream:
                    self._check_cancel(cancel_event, monitor_callback, "streaming response")
                    event_type = getattr(event, "type", "")
                    if event_type == "response.output_text.delta":
                        delta = getattr(event, "delta", "")
                        if delta:
                            self._emit(monitor_callback, delta)
                    elif event_type == "response.output_text.done":
                        self._emit(monitor_callback, "\n[stream] response.output_text.done\n")
                    elif event_type in {
                        "response.created",
                        "response.in_progress",
                        "response.web_search_call.in_progress",
                        "response.web_search_call.searching",
                        "response.web_search_call.completed",
                        "response.completed",
                    }:
                        self._emit(monitor_callback, f"\n[stream] {event_type}\n")
                    elif event_type:
                        self._emit(monitor_callback, f"\n[stream] {event_type}\n")
                    elif "error" in event_type:
                        self._emit(monitor_callback, f"\n[stream] {event_type}: {event}\n")
                return stream.get_final_response()
        except Exception as exc:
            if isinstance(exc, SimulationCancelledError):
                raise
            self._emit(
                monitor_callback,
                f"\n[API] Streaming failed, falling back to non-stream request: {exc}\n",
            )
            self._check_cancel(cancel_event, monitor_callback, "before non-stream fallback")
            return self.client.responses.create(**request_payload)

    @staticmethod
    def _extract_text(response: Any) -> str:
        output_text = getattr(response, "output_text", None)
        if output_text:
            return output_text

        chunks: list[str] = []
        for item in getattr(response, "output", []) or []:
            for content in getattr(item, "content", []) or []:
                text = getattr(content, "text", None)
                if text:
                    chunks.append(text)

        if not chunks:
            raise OpenAIServiceError("OpenAI response did not include text output.")
        return "\n".join(chunks)

    @staticmethod
    def _parse_json(raw_text: str) -> Any:
        text = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
        if fence_match:
            text = fence_match.group(1).strip()
        return json.loads(text)

    @staticmethod
    def _emit(callback: Callable[[str], None] | None, message: str) -> None:
        if callback:
            callback(message)

    @staticmethod
    def _check_cancel(
        cancel_event: threading.Event | None,
        monitor_callback: Callable[[str], None] | None,
        stage: str,
    ) -> None:
        if cancel_event and cancel_event.is_set():
            OpenAIClient._emit(monitor_callback, f"\n[cancel] Stop requested during {stage}.\n")
            raise SimulationCancelledError("Simulation stopped by user.")

    @staticmethod
    def _language_instruction(language: str) -> str:
        if language == "english":
            return "Write all user-facing fields in English."
        return "Write user-facing fields in the same language as the event when practical; otherwise use Korean."
