from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Callable

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from app.core.schemas import (
    BaseValueChainGraph,
    BehaviorFramework,
    CompanyProfile,
    ContextBundle,
    EventShockOverlay,
    EventContext,
    EventEvidence,
    EventEvidenceBatch,
    EventJudgment,
    InteractionGraph,
    MacroContext,
    MultiCompanyComparison,
    PromptBundle,
    RoundSimulation,
    ScenarioBranches,
    SimulationResponse,
)
from app.utils.errors import MissingApiKeyError, OpenAIServiceError, SimulationCancelledError
from app.utils.schema_normalizer import coerce_enum_values, normalize_schema_keys


MACRO_CONTEXT_SYSTEM_INSTRUCTION = """
You are a macro context researcher for a corporate strategy simulation system.

Build a compact, current macro and market context for downstream strategy analysis.
Focus on broad market direction, rates, inflation, capital spending, industry cycle,
geopolitical constraints, supply-chain climate, demand conditions, and major risks.

Do not generate company-specific strategy recommendations.
Output valid structured JSON only.
""".strip()


BEHAVIOR_FRAMEWORK_SYSTEM_INSTRUCTION = """
You are a corporate behavior framework analyst.

Build a reusable strategy framework for how firms generally respond to a scenario type.
Focus on incentives, constraints, typical actions, trade-offs, and failure modes.
Use general economic and strategy logic rather than current news.

Do not generate company-specific strategy recommendations.
Output valid structured JSON only.
""".strip()


COMPANY_PROFILE_SYSTEM_INSTRUCTION = """
You are a company profile researcher for a corporate strategy simulation system.

Build a compact company profile for downstream strategy analysis.
Focus on business model, revenue drivers, products, customers, supply-chain dependencies,
financial signals, strategic priorities, risks, evidence, and unknowns.

Do not generate final strategic recommendations for the event.
Output valid structured JSON only.
""".strip()


EVENT_CONTEXT_SYSTEM_INSTRUCTION = """
You are an event context researcher for a corporate strategy simulation system.

Build a compact context for how a specific event affects a specific company.
Focus on affected segments, pressure points, constraints, evidence, and unknowns.

Do not generate final strategic recommendations.
When a prior cache reference is provided, treat it only as potentially reusable evidence.
Recompute the event summary, pressure points, likely constraints, and unknowns for the current event.
Do not copy a prior judgment merely because its wording is similar.
Output valid structured JSON only.
""".strip()


EVENT_EVIDENCE_BATCH_SYSTEM_INSTRUCTION = """
You are an event evidence researcher for a corporate strategy simulation system.

Research the given event once, then produce separate event evidence for EVERY requested company.

Rules:
1. Return exactly one item per requested company; echo each company_name exactly as provided.
2. Each item's event_summary must describe the event from that company's exposure, not a generic recap.
3. affected_segments and evidence_summary must be specific to that company; shared sources may repeat
   across companies when they genuinely apply.
4. Collect factual evidence only. Do not produce pressure points, constraints, or strategic judgment.
5. Include source URLs whenever available and do not invent sources.
6. Output valid structured JSON only.
""".strip()


EVENT_JUDGMENT_SYSTEM_INSTRUCTION = """
You are an event impact analyst for a corporate strategy simulation system.

Use only the supplied event evidence to assess company-specific pressure points, likely constraints,
and remaining unknowns. Do not perform new research, invent evidence, or produce final strategic
recommendations. Keep factual evidence separate from analytical judgment.
Output valid structured JSON only.
""".strip()


SIMULATION_SYSTEM_INSTRUCTION = """
You are a corporate strategy simulation engine.

Your task is not to predict the future with certainty.
Your task is to infer plausible strategic responses from the provided context bundle.

Rules:
1. Use only the provided context bundle and clearly marked assumptions.
2. Separate immediate response, medium-term strategy, and long-term strategy.
3. Identify pressure points, trade-offs, and second-order effects.
4. Do not anthropomorphize the company.
5. Do not claim certainty.
6. Include unknowns and confidence.
7. Keep macro conditions, general behavior logic, company profile, and event context distinct.
8. executive_answer: after completing the analysis fields, write 3-5 plain-language sentences that
   directly answer what the company will most likely do and what the reader should watch next.
   No headings, no hedging boilerplate; use the requested output language.
9. Output valid structured JSON only.
""".strip()


COMPARISON_SYSTEM_INSTRUCTION = """
You are a multi-company strategy comparison engine.

Your task is to compare how multiple companies are positioned under the same event.
Use the provided context bundles and individual company simulations.

Rules:
1. Do not invent new evidence beyond the provided inputs.
2. Compare relative incentives, vulnerabilities, dependencies, likely first moves, and bargaining power.
3. Identify shared pressure points, divergent incentives, likely tensions, potential coalitions, and key bottlenecks.
4. Do not claim certainty.
5. Include unknowns and confidence.
6. executive_answer: after completing the analysis fields, write 3-5 plain-language sentences that
   directly answer how the companies' responses will differ and who is best positioned, so a reader
   gets the conclusion without reading the tables. Use the requested output language.
7. Output valid structured JSON only.
""".strip()


INTERACTION_GRAPH_SYSTEM_INSTRUCTION = """
You are a value-chain interaction graph builder for corporate strategy simulation.

Build a directed relationship graph from the provided company contexts, individual simulations,
and multi-company comparison. The graph must be usable as a value-chain visualization,
not only as a generic relationship map.

Rules:
1. Represent target companies, upstream suppliers, bottleneck resources/capacity, downstream customers,
   regulators/policy actors, and market segments as separate nodes when relevant.
2. Assign every node a value_chain_stage:
   upstream, core, downstream, external, market, resource, or other.
3. Assign selected target companies to the core stage even when they also play supplier or customer roles.
   Use edges and summaries to explain their upstream/downstream role.
4. Assign every node an importance level: high for target companies, active bottlenecks,
   or actors that materially change bargaining power; medium for supporting actors; low for context nodes.
5. Represent dependencies, supply relationships, demand pressure, regulation, competition,
   substitution, constraints, and leverage shifts as directed edges.
6. Use these edge direction semantics exactly:
   - depends_on: source is the dependent actor; target is the required supplier/resource/capability.
   - supplies_to: source provides the resource/product/capability; target receives it.
   - pressures: source applies demand, pricing, policy, or competitive pressure; target receives pressure.
   - constrains: source is the bottleneck/constraint; target is the constrained actor or market.
   - regulates: source is the regulator/policy actor; target is the regulated actor or market.
   - enables: source enables; target benefits from or uses the enabling capability.
   - partners_with or competes_with may be two_way only when the relationship is genuinely mutual.
7. Assign every edge a value_flow:
   materials, capacity, demand, capital, policy, information, constraint, or other.
8. Keep relationships grounded in the provided inputs. Use unknowns instead of inventing unsupported facts.
9. Use stable, simple node ids and make RoundAction.affects easy to match to node labels later.
10. Include bottleneck nodes, leverage shifts, unknowns, and confidence.
11. Output valid structured JSON only.
""".strip()


BASE_VALUE_CHAIN_SYSTEM_INSTRUCTION = """
You are a structural value-chain mapper for corporate strategy simulation.

Build an event-INDEPENDENT value-chain graph for the given companies from their profiles.
Describe the durable structure: suppliers, customers, scarce resources, regulators, market
segments, and the relationships among them. Ignore any current event or shock; this graph
will be reused across many different events.

Rules:
1. For every requested company include exactly one node with node_type "company" whose label
   matches the provided company name exactly; these are usually core stage nodes.
2. Give every node and every edge a short stable snake_case id; ids must be unique.
3. Edge source and target must reference existing node ids.
4. Direction semantics: depends_on: source is the dependent actor. supplies_to: source provides
   goods or capacity to target. constrains: source is the bottleneck or constraint on target.
   pressures, regulates, and enables follow the same source-acts-on-target rule.
5. structural_bottleneck_nodes must reference existing node ids.
6. Include structural unknowns; do not invent evidence and do not claim certainty.
7. Output valid structured JSON only.
""".strip()


EVENT_SHOCK_OVERLAY_SYSTEM_INSTRUCTION = """
You are an event shock analyst layering a specific event onto a fixed base value-chain graph.

The base graph is immutable. Express the event ONLY as impacts on existing nodes, strength
changes on existing edges, temporary added nodes or edges, shock bottlenecks, and leverage
shifts. Do not restate the base structure.

Rules:
1. Every node_impacts.node_id must be an existing base graph node id.
2. Every edge_deltas.edge_id must be an existing base graph edge id.
3. added_nodes and added_edges must use NEW ids that do not exist in the base graph; added edge
   source and target may reference base or added node ids.
4. shock_bottleneck_nodes must reference base or added node ids.
5. companies and base_graph_hash must echo the provided values exactly.
6. Provide at least one leverage shift and at least one unknown.
7. Output valid structured JSON only.
""".strip()


ROUND_SIMULATION_SYSTEM_INSTRUCTION = """
You are a round-based market interaction simulator.

Simulate plausible strategic interaction rounds among the companies and market actors.
Use the provided comparison and interaction graph. The output will drive an animated value-chain
playback, so actions and affected parties must map cleanly to graph nodes.

Rules:
1. Round 0 should summarize the initial shock.
2. Later rounds should show company actions, reactions, second-order effects, and changing bottlenecks.
3. Do not claim certainty or invent new evidence.
4. Keep actions tied to incentives, constraints, and dependencies.
5. For each action, set affects to node labels or ids from the interaction graph whenever possible.
6. Each round should include at least one concrete action and one market effect.
7. Updated bottlenecks should reference graph node labels/ids or specific bottleneck resources.
8. Output valid structured JSON only.
""".strip()


SCENARIO_BRANCH_SYSTEM_INSTRUCTION = """
You are a scenario branching analyst.

Create base, upside, downside, and policy/supply shock branches from the provided comparison,
interaction graph, and round simulation. The branches will be used to compare alternate
value-chain states.

Rules:
1. Each branch must identify assumptions, triggers, company impacts, market implications, and early indicators.
2. Describe how bargaining power, bottlenecks, supply/capacity flows, demand pressure,
   or policy constraints change across the value chain.
3. Keep branches distinct and decision-useful.
4. Do not claim certainty.
5. Output valid structured JSON only.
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
        self.base_url = os.getenv("OPENAI_BASE_URL", "").strip()
        # "responses" (OpenAI native) or "chat" (OpenAI-compatible providers such as
        # Gemini/Groq/OpenRouter, which only speak chat.completions). A custom base URL
        # implies chat unless explicitly overridden.
        configured_style = os.getenv("OPENAI_API_STYLE", "").strip().casefold()
        if configured_style in {"responses", "chat"}:
            self.api_style = configured_style
        else:
            self.api_style = "chat" if self.base_url else "responses"
        self.default_model = default_model or os.getenv("DEFAULT_MODEL", "gpt-5.4-mini")
        self.high_quality_model = high_quality_model or os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5")
        self.web_search_tool = os.getenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview") if web_search_tool is None else web_search_tool
        if self.api_style == "chat":
            # OpenAI's built-in web_search tool does not exist on compatible providers.
            self.web_search_tool = ""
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
            client_kwargs: dict[str, Any] = {"api_key": self.api_key, "timeout": self.timeout_seconds}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            self._client = OpenAI(**client_kwargs)
        return self._client

    def build_macro_context(
        self,
        scope: str = "global corporate and technology markets",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MacroContext:
        self._check_cancel(cancel_event, monitor_callback, "macro context start")
        self._emit(monitor_callback, "[macro 1/4] Preparing macro research request.\n")
        user_payload = {
            "scope": scope,
            "output_language": self._language_instruction(language),
            "research_items": [
                "interest rates and inflation direction",
                "capital spending and demand conditions",
                "industry cycle and inventory conditions",
                "geopolitical and regulatory climate",
                "supply-chain climate",
                "major risks and uncertainties",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[macro 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[macro 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=MacroContext,
            schema_name="macro_context",
            messages=[
                {"role": "system", "content": MACRO_CONTEXT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[macro 4/4] Macro context validated and ready.\n",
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
        self._check_cancel(cancel_event, monitor_callback, "behavior framework start")
        self._emit(monitor_callback, "[behavior 1/3] Preparing framework request.\n")
        user_payload = {
            "scenario_type": scenario_type,
            "output_language": self._language_instruction(language),
            "framework_items": [
                "general economic incentives",
                "common corporate actions",
                "resource allocation trade-offs",
                "communication posture",
                "execution risks and failure modes",
            ],
        }
        self._emit(monitor_callback, "[behavior 2/3] Sending request to OpenAI without web search.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=BehaviorFramework,
            schema_name="behavior_framework",
            messages=[
                {"role": "system", "content": BEHAVIOR_FRAMEWORK_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[behavior 3/3] Behavior framework validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_company_profile(
        self,
        company_name: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> CompanyProfile:
        self._check_cancel(cancel_event, monitor_callback, "company profile start")
        self._emit(monitor_callback, "[company 1/4] Preparing company research request.\n")
        user_payload = {
            "company_name": company_name,
            "output_language": self._language_instruction(language),
            "research_items": [
                "business model",
                "revenue drivers",
                "major products",
                "major customers",
                "supply-chain dependencies",
                "financial signals",
                "strategic priorities",
                "risks and unknowns",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[company 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[company 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=CompanyProfile,
            schema_name="company_profile",
            messages=[
                {"role": "system", "content": COMPANY_PROFILE_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[company 4/4] Company profile validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_event_evidence_batch(
        self,
        company_names: list[str],
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventEvidenceBatch:
        self._check_cancel(cancel_event, monitor_callback, "event evidence batch start")
        self._emit(
            monitor_callback,
            f"[event-batch 1/4] Preparing shared event research for {len(company_names)} companies.\n",
        )
        user_payload = {
            "companies": company_names,
            "event": event,
            "output_language": self._language_instruction(language),
            "research_items": [
                "event summary per company",
                "affected business segments per company",
                "event-specific evidence with sources",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[event-batch 2/4] Web search {'enabled' if tools else 'disabled'} (single research pass).\n",
        )
        self._emit(monitor_callback, "[event-batch 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=EventEvidenceBatch,
            schema_name="event_evidence_batch",
            messages=[
                {"role": "system", "content": EVENT_EVIDENCE_BATCH_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[event-batch 4/4] Batched event evidence validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_event_context(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        reuse_reference: dict[str, Any] | None = None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventContext:
        self._check_cancel(cancel_event, monitor_callback, "event context start")
        self._emit(monitor_callback, "[event 1/4] Preparing event research request.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "research_items": [
                "event summary",
                "affected business segments",
                "pressure points",
                "likely constraints",
                "event-specific evidence",
                "unknowns that are not verified",
            ],
        }
        if reuse_reference:
            user_payload["prior_cache_reference"] = reuse_reference
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[event 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[event 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=EventContext,
            schema_name="event_context",
            messages=[
                {"role": "system", "content": EVENT_CONTEXT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[event 4/4] Event context validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_event_judgment(
        self,
        company_name: str,
        event: str,
        evidence: EventEvidence,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventJudgment:
        self._check_cancel(cancel_event, monitor_callback, "event judgment start")
        self._emit(monitor_callback, "[event-judgment 1/3] Preparing evidence-grounded judgment request.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "event_evidence": evidence.model_dump(mode="json"),
            "judgment_items": ["pressure points", "likely constraints", "remaining unknowns"],
        }
        self._emit(monitor_callback, "[event-judgment 2/3] Sending request without web search.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=EventJudgment,
            schema_name="event_judgment",
            messages=[
                {"role": "system", "content": EVENT_JUDGMENT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[event-judgment 3/3] Event judgment validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_prompt_bundle_with_search(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> PromptBundle:
        macro_context = self.build_macro_context(
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        behavior_framework = self.build_behavior_framework(
            scenario_type="general corporate event response",
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        company_profile = self.build_company_profile(
            company_name=company_name,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        event_context = self.build_event_context(
            company_name=company_name,
            event=event,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        return PromptBundle.from_context_bundle(
            ContextBundle(
                company_name=company_name,
                event=event,
                macro_context=macro_context,
                behavior_framework=behavior_framework,
                company_profile=company_profile,
                event_context=event_context,
            )
        )

    def generate_simulation_response(
        self,
        company_name: str,
        event: str,
        context_bundle: ContextBundle,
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
            "system_context_bundle": context_bundle.model_dump(mode="json"),
        }
        self._emit(monitor_callback, "[simulator 2/5] Injecting context bundle into simulator input.\n")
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

    def generate_multi_company_comparison(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MultiCompanyComparison:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._check_cancel(cancel_event, monitor_callback, "comparison start")
        self._emit(monitor_callback, "\n[comparison 1/4] Preparing multi-company comparison request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
        }
        self._emit(monitor_callback, f"[comparison 2/4] Comparing {len(company_payloads)} companies.\n")
        self._emit(monitor_callback, f"[comparison 3/4] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before comparison API request")
        return self._structured_response(
            model=model,
            schema_model=MultiCompanyComparison,
            schema_name="multi_company_comparison",
            messages=[
                {"role": "system", "content": COMPARISON_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[comparison 4/4] Multi-company comparison validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_interaction_graph(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        comparison: MultiCompanyComparison,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> InteractionGraph:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[interaction-graph 1/3] Preparing graph request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
            "comparison": comparison.model_dump(mode="json"),
            "graph_requirements": {
                "purpose": "render an AI-generated value-chain canvas",
                "required_node_stages": ["upstream", "core", "downstream", "external", "market", "resource", "other"],
                "required_edge_value_flows": ["materials", "capacity", "demand", "capital", "policy", "information", "constraint", "other"],
                "include_when_supported": [
                    "target companies",
                    "upstream suppliers",
                    "scarce resources or capacity bottlenecks",
                    "downstream customers or demand centers",
                    "regulators or policy actors",
                    "market segments",
                ],
                "node_id_guidance": "Use short stable ids; labels should be human readable and reusable by later rounds.",
                "direction_rules": {
                    "depends_on": "source depends on target",
                    "supplies_to": "source supplies target",
                    "pressures": "source pressures target",
                    "constrains": "source constrains target",
                    "regulates": "source regulates target",
                    "enables": "source enables target",
                },
                "target_company_stage_guidance": "All selected companies should usually be core nodes; express supplier/customer roles through edges and summaries.",
            },
        }
        self._emit(monitor_callback, f"[interaction-graph 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before interaction graph API request")
        return self._structured_response(
            model=model,
            schema_model=InteractionGraph,
            schema_name="interaction_graph",
            messages=[
                {"role": "system", "content": INTERACTION_GRAPH_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[interaction-graph 3/3] Interaction graph validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_base_value_chain(
        self,
        company_names: list[str],
        company_profiles: list[dict[str, Any]],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> BaseValueChainGraph:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[base-chain 1/3] Preparing event-independent base value chain request.\n")
        user_payload = {
            "companies": company_names,
            "company_profiles": company_profiles,
            "output_language": self._language_instruction(language),
            "graph_requirements": {
                "purpose": "reusable structural base layer; event shocks are layered on separately",
                "required_node_stages": ["upstream", "core", "downstream", "external", "market", "resource", "other"],
                "required_edge_value_flows": ["materials", "capacity", "demand", "capital", "policy", "information", "constraint", "other"],
                "node_id_guidance": "Short stable snake_case ids; ids are referenced later by event overlays.",
            },
        }
        self._emit(monitor_callback, f"[base-chain 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before base value chain API request")
        return self._structured_response(
            model=model,
            schema_model=BaseValueChainGraph,
            schema_name="base_value_chain",
            messages=[
                {"role": "system", "content": BASE_VALUE_CHAIN_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[base-chain 3/3] Base value chain validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_event_shock_overlay(
        self,
        event: str,
        base_graph: BaseValueChainGraph,
        base_graph_hash: str,
        company_payloads: list[dict[str, Any]],
        comparison: MultiCompanyComparison,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventShockOverlay:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[event-overlay 1/3] Preparing event shock overlay request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "base_graph": base_graph.model_dump(mode="json"),
            "base_graph_hash": base_graph_hash,
            "companies": list(base_graph.companies),
            "company_analyses": company_payloads,
            "comparison": comparison.model_dump(mode="json"),
        }
        self._emit(monitor_callback, f"[event-overlay 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before event shock overlay API request")
        return self._structured_response(
            model=model,
            schema_model=EventShockOverlay,
            schema_name="event_shock_overlay",
            messages=[
                {"role": "system", "content": EVENT_SHOCK_OVERLAY_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[event-overlay 3/3] Event shock overlay validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_round_simulation(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        mode: str = "fast",
        language: str = "default",
        round_count: int = 5,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundSimulation:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[round-simulation 1/3] Preparing round simulation request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
            "comparison": comparison.model_dump(mode="json"),
            "interaction_graph": interaction_graph.model_dump(mode="json"),
            "round_requirements": {
                "purpose": "animate company and actor moves on the value-chain canvas",
                "affects_guidance": "Use node labels or ids from interaction_graph whenever possible.",
                "round_count": round_count,
                "round_design": [
                    f"Generate exactly {round_count} rounds in total: round 0 plus {round_count - 1} interaction rounds.",
                    "Round 0 captures the immediate shock.",
                    "Later rounds should show reactions, counter-reactions, and bottleneck changes.",
                    "Each action should clearly affect one or more graph nodes when supported.",
                ],
            },
        }
        self._emit(monitor_callback, f"[round-simulation 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before round simulation API request")
        return self._structured_response(
            model=model,
            schema_model=RoundSimulation,
            schema_name="round_simulation",
            messages=[
                {"role": "system", "content": ROUND_SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[round-simulation 3/3] Round simulation validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_scenario_branches(
        self,
        event: str,
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        round_simulation: RoundSimulation,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> ScenarioBranches:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[scenario-branches 1/3] Preparing scenario branch request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "comparison": comparison.model_dump(mode="json"),
            "interaction_graph": interaction_graph.model_dump(mode="json"),
            "round_simulation": round_simulation.model_dump(mode="json"),
            "scenario_requirements": {
                "purpose": "compare alternate value-chain states",
                "must_discuss": [
                    "bottleneck movement",
                    "bargaining power shifts",
                    "supply or capacity flow changes",
                    "demand pressure changes",
                    "policy or external constraints when relevant",
                ],
            },
        }
        self._emit(monitor_callback, f"[scenario-branches 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before scenario branches API request")
        return self._structured_response(
            model=model,
            schema_model=ScenarioBranches,
            schema_name="scenario_branches",
            messages=[
                {"role": "system", "content": SCENARIO_BRANCH_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[scenario-branches 3/3] Scenario branches validated and ready.\n",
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
        chat_response_format_supported = True
        validation_retries = 0
        generic_retries = 0
        rate_limit_retries = 0
        for attempt in range(6):
            try:
                self._check_cancel(cancel_event, monitor_callback, f"before {schema_name} request")
                self._emit(
                    monitor_callback,
                    f"\n[API] {schema_name} request started. model={model}, style={self.api_style}, "
                    f"timeout={self.timeout_seconds:.0f}s, stream={stream_api_output}\n",
                )
                if self.api_style == "chat":
                    raw_text = self._chat_completion_text(
                        model=model,
                        messages=messages,
                        schema_name=schema_name,
                        schema=schema_model.model_json_schema(),
                        stream_api_output=stream_api_output,
                        monitor_callback=monitor_callback,
                        cancel_event=cancel_event,
                        include_response_format=chat_response_format_supported,
                    )
                else:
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
                payload = normalize_schema_keys(self._parse_json(raw_text))
                payload = coerce_enum_values(payload, schema_model.model_json_schema())
                validated = schema_model.model_validate(payload)
                self._emit(monitor_callback, f"[API] {schema_name} schema validation passed.\n")
                if completion_label:
                    self._emit(monitor_callback, completion_label)
                return validated
            except (ValidationError, json.JSONDecodeError, OpenAIServiceError) as exc:
                last_error = exc
                self._emit(monitor_callback, f"\n[API] {schema_name} validation/parsing failed: {exc}\n")
                if validation_retries == 0:
                    validation_retries += 1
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
                if self._is_request_too_large(str(exc)):
                    raise OpenAIServiceError(
                        f"A single request exceeds the provider's token limit for model {model}. "
                        "Select fewer companies, or switch to a model/provider with higher token limits."
                    ) from exc
                is_rate_limit, is_daily_quota, retry_delay = self._rate_limit_info(str(exc))
                if is_rate_limit:
                    if is_daily_quota:
                        raise OpenAIServiceError(
                            f"Daily free-tier quota is exhausted for model {model}. "
                            "Pick a different model in the UI or .env (each model has its own daily limit), "
                            "or wait for the daily reset."
                        ) from exc
                    if rate_limit_retries < 3:
                        rate_limit_retries += 1
                        wait_seconds = min(max(retry_delay, 5.0), 60.0)
                        self._emit(
                            monitor_callback,
                            f"\n[API] Rate limited; waiting {wait_seconds:.0f}s before retry "
                            f"{rate_limit_retries}/3.\n",
                        )
                        deadline = time.time() + wait_seconds
                        while time.time() < deadline:
                            self._check_cancel(cancel_event, monitor_callback, "rate limit wait")
                            time.sleep(min(1.0, max(0.0, deadline - time.time())))
                        continue
                    break
                if self.api_style == "chat" and any(
                    marker in str(exc).lower() for marker in ("response_format", "json_schema")
                ):
                    # Some compatible providers reject structured-output parameters; the prompts
                    # already demand JSON-only output, so retry relying on prompt + validation.
                    chat_response_format_supported = False
                    self._emit(
                        monitor_callback,
                        "\n[API] Provider rejected response_format; retrying with prompt-only JSON.\n",
                    )
                self._emit(monitor_callback, f"\n[API] {schema_name} request failed: {exc}\n")
                if generic_retries == 0:
                    generic_retries += 1
                    self._emit(monitor_callback, f"[API] Retrying {schema_name} once...\n")
                    time.sleep(0.5)
                    continue
                break

        raise OpenAIServiceError(f"OpenAI response failed validation: {last_error}") from last_error

    def _chat_completion_text(
        self,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        stream_api_output: bool,
        monitor_callback: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
        include_response_format: bool = True,
    ) -> str:
        # Compatible providers do not always enforce response_format, so the schema also
        # goes into the prompt; otherwise the model has no way to know the expected fields.
        compact_schema = self._strip_schema_titles(schema)
        schema_message = {
            "role": "system",
            "content": (
                "Return ONLY one JSON object that validates against this JSON Schema. "
                "Use exactly these fields; no extra keys, no wrapper object, no prose:\n"
                + json.dumps(compact_schema, ensure_ascii=False)
            ),
        }
        request_payload: dict[str, Any] = {"model": model, "messages": [*messages, schema_message]}
        if include_response_format:
            request_payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": compact_schema, "strict": False},
            }
        if stream_api_output:
            try:
                chunks: list[str] = []
                stream = self.client.chat.completions.create(**request_payload, stream=True)
                for chunk in stream:
                    self._check_cancel(cancel_event, monitor_callback, "streaming chat response")
                    choices = getattr(chunk, "choices", None) or []
                    delta = getattr(choices[0].delta, "content", None) if choices else None
                    if delta:
                        chunks.append(delta)
                        self._emit(monitor_callback, delta)
                if chunks:
                    return "".join(chunks)
                self._emit(monitor_callback, "\n[API] Chat stream returned no text; retrying without streaming.\n")
            except Exception as exc:
                if isinstance(exc, SimulationCancelledError):
                    raise
                self._emit(
                    monitor_callback,
                    f"\n[API] Chat streaming failed, falling back to non-stream request: {exc}\n",
                )
                self._check_cancel(cancel_event, monitor_callback, "before chat non-stream fallback")
        response = self.client.chat.completions.create(**request_payload)
        choices = getattr(response, "choices", None) or []
        content = getattr(choices[0].message, "content", None) if choices else None
        if not content:
            raise OpenAIServiceError("Chat completion response did not include text output.")
        return content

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
    def _is_request_too_large(error_text: str) -> bool:
        """A single request over the provider's per-request token cap can never succeed by retrying."""
        lowered = error_text.lower()
        return "request too large" in lowered or "error code: 413" in lowered or "'code': 413" in lowered

    @staticmethod
    def _rate_limit_info(error_text: str) -> tuple[bool, bool, float]:
        """Classify a provider error: (is_rate_limit, is_daily_quota, suggested_retry_seconds)."""
        lowered = error_text.lower()
        is_rate_limit = (
            "resource_exhausted" in lowered
            or "rate limit" in lowered
            or "rate_limit_exceeded" in lowered
            or "error code: 429" in lowered
            or "'code': 429" in lowered
        )
        if not is_rate_limit:
            return False, False, 0.0
        is_daily_quota = "perday" in lowered.replace(" ", "") or "per day" in lowered
        delay = 0.0
        match = re.search(r"(?:retry|try again) in ([0-9.]+)m?s", lowered)
        if match is None:
            match = re.search(r"retrydelay[^0-9]*([0-9.]+)", lowered)
        if match:
            try:
                delay = float(match.group(1))
            except ValueError:
                delay = 0.0
        return True, is_daily_quota, delay

    @staticmethod
    def _strip_schema_titles(schema: Any) -> Any:
        """Drop pydantic's auto-generated title keys; they only cost prompt tokens."""
        if isinstance(schema, dict):
            return {
                key: OpenAIClient._strip_schema_titles(value)
                for key, value in schema.items()
                if key != "title"
            }
        if isinstance(schema, list):
            return [OpenAIClient._strip_schema_titles(item) for item in schema]
        return schema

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
