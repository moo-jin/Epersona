from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from app.core.schemas import PromptBundle, SimulationResponse
from app.utils.errors import MissingApiKeyError, OpenAIServiceError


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
        self.web_search_tool = web_search_tool or os.getenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview")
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
    ) -> PromptBundle:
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
        return self._structured_response(
            model=self.default_model,
            schema_model=PromptBundle,
            schema_name="prompt_bundle",
            messages=[
                {"role": "system", "content": PROMPT_BUILDER_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=[{"type": self.web_search_tool}],
        )

    def generate_simulation_response(
        self,
        company_name: str,
        event: str,
        prompt_bundle: PromptBundle,
        mode: str = "fast",
        language: str = "default",
    ) -> SimulationResponse:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "system_prompt_bundle": prompt_bundle.model_dump(mode="json"),
        }
        return self._structured_response(
            model=model,
            schema_model=SimulationResponse,
            schema_name="simulation_response",
            messages=[
                {"role": "system", "content": SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
        )

    def _structured_response(
        self,
        model: str,
        schema_model: type[BaseModel],
        schema_name: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, str]] | None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = self.client.responses.create(
                    model=model,
                    input=messages,
                    tools=tools or None,
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": schema_name,
                            "schema": schema_model.model_json_schema(),
                            "strict": False,
                        }
                    },
                )
                raw_text = self._extract_text(response)
                payload = self._parse_json(raw_text)
                return schema_model.model_validate(payload)
            except (ValidationError, json.JSONDecodeError, OpenAIServiceError) as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                break
            except Exception as exc:
                last_error = exc
                if "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
                    raise OpenAIServiceError(
                        f"OpenAI request timed out after {self.timeout_seconds:.0f} seconds. "
                        "Try Fast mode, a shorter event description, or run again later."
                    ) from exc
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                break

        raise OpenAIServiceError(f"OpenAI response failed validation: {last_error}") from last_error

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
    def _language_instruction(language: str) -> str:
        if language == "english":
            return "Write all user-facing fields in English."
        return "Write user-facing fields in the same language as the event when practical; otherwise use Korean."
