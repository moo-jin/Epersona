"""Bundled example scenarios: full result payloads viewable with zero AI calls.

The JSON packs under demo_scenarios/ hold hand-written synthesis outputs
(comparison, interaction graph, rounds, scenario branches). This module turns
them into the same result payload shape a real run emits, so the web UI can
replay them through the normal render path for onboarding.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.formatter import Formatter
from app.core.schemas import (
    InteractionGraph,
    MultiCompanyComparison,
    RoundSimulation,
    ScenarioBranches,
)
from pydantic import ValidationError

from app.utils.file_utils import PROJECT_ROOT, parse_model

DEMO_DIR = PROJECT_ROOT / "demo_scenarios"


def _default_for(field_name: str) -> Any:
    if "confidence" in field_name:
        return 0.7
    if field_name.endswith("_count"):
        return 0
    return ""


def _parse_lenient(model_type, data):
    """Parse hand-written demo data, filling missing required leaves with defaults.

    Demo packs are curated by hand and may omit bookkeeping fields (confidence
    scores etc.); those defaults are cosmetic for a replay, so fill rather than fail.
    """
    for _ in range(8):
        try:
            return parse_model(model_type, data)
        except ValidationError as exc:
            patched = False
            for error in exc.errors():
                if error.get("type") != "missing":
                    continue
                target = data
                for key in error["loc"][:-1]:
                    try:
                        target = target[key]
                    except (KeyError, IndexError, TypeError):
                        target = None
                        break
                leaf = error["loc"][-1]
                if isinstance(target, dict) and leaf not in target:
                    target[leaf] = _default_for(str(leaf))
                    patched = True
            if not patched:
                raise
    return parse_model(model_type, data)


def list_demo_scenarios() -> list[dict[str, Any]]:
    demos: list[dict[str, Any]] = []
    if not DEMO_DIR.exists():
        return demos
    for path in sorted(DEMO_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            comparison = data.get("comparison", {})
            graph_nodes = data.get("interaction_graph", {}).get("nodes", [])
            companies = [
                str(node.get("label", ""))
                for node in graph_nodes
                if node.get("node_type") == "company" and node.get("label")
            ]
            demos.append(
                {
                    "id": path.stem,
                    "event_summary": str(comparison.get("event_summary", path.stem))[:160],
                    "companies": companies[:6],
                }
            )
        except (OSError, json.JSONDecodeError):
            continue
    return demos


def load_demo_scenario(demo_id: str) -> dict[str, Any] | None:
    safe_id = "".join(ch for ch in demo_id if ch.isalnum() or ch in "-_")
    path = DEMO_DIR / f"{safe_id}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))

    formatter = Formatter()
    comparison = _parse_lenient(MultiCompanyComparison, data["comparison"])
    interaction_graph = _parse_lenient(InteractionGraph, data["interaction_graph"])
    round_simulation = _parse_lenient(RoundSimulation, data["round_simulation"])
    scenario_branches = _parse_lenient(ScenarioBranches, data["scenario_branches"])

    return {
        "result_type": "multi_company_comparison",
        "demo": True,
        "demo_id": safe_id,
        "comparison": comparison.model_dump(mode="json"),
        "comparison_markdown": formatter.comparison_to_markdown(comparison),
        "interaction_graph": interaction_graph.model_dump(mode="json"),
        "interaction_graph_markdown": formatter.interaction_graph_to_markdown(interaction_graph),
        "round_simulation": round_simulation.model_dump(mode="json"),
        "round_simulation_markdown": formatter.round_simulation_to_markdown(round_simulation),
        "scenario_branches": scenario_branches.model_dump(mode="json"),
        "scenario_branches_markdown": formatter.scenario_branches_to_markdown(scenario_branches),
        "evidence_quality": None,
        "company_results": [],
        "used_web_search": False,
    }
