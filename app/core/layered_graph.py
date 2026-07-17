from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.core.schemas import (
    BaseValueChainEdge,
    BaseValueChainGraph,
    EventShockOverlay,
    GraphEdgeDelta,
    GraphNodeImpact,
    InteractionEdge,
    InteractionGraph,
    InteractionNode,
    LayeredGraphArtifacts,
)
from app.utils.file_utils import (
    BASE_VALUE_CHAIN_CACHE_DIR,
    EVENT_GRAPH_OVERLAY_CACHE_DIR,
    cache_key,
    cache_ttl_hours,
    model_to_dict,
    payload_hash,
    read_cache,
    write_cache,
)


BASE_VALUE_CHAIN_CONTRACT_VERSION = "base_value_chain_v1"
EVENT_GRAPH_OVERLAY_CONTRACT_VERSION = "event_graph_overlay_v1"

_STRENGTH_LEVELS = ("low", "medium", "high")
_IMPORTANCE_RANK = {"low": 0, "medium": 1, "high": 2}
_SEVERITY_IMPORTANCE = {"low": "low", "medium": "medium", "high": "high", "critical": "high"}


class LayeredGraphValidationError(ValueError):
    pass


def base_graph_hash(graph: BaseValueChainGraph) -> str:
    return payload_hash(model_to_dict(graph))


def resolve_layered_graph(
    base_graph: BaseValueChainGraph,
    overlay: EventShockOverlay,
) -> LayeredGraphArtifacts:
    _validate_layer_contract(base_graph, overlay)

    impacts = {impact.node_id: impact for impact in overlay.node_impacts}
    nodes = [*_resolved_nodes(base_graph.nodes, impacts), *_resolved_nodes(overlay.added_nodes, impacts)]
    base_edges = {edge.id: edge for edge in base_graph.edges}
    deltas = {delta.edge_id: delta for delta in overlay.edge_deltas}
    edges = [
        _resolve_edge(edge, deltas.get(edge.id))
        for edge in base_graph.edges
        if deltas.get(edge.id) is None or deltas[edge.id].status != "suspended"
    ]
    edges.extend(_resolve_edge(edge, None) for edge in overlay.added_edges)

    bottlenecks = _dedupe([*base_graph.structural_bottleneck_nodes, *overlay.shock_bottleneck_nodes])
    unknowns = _dedupe([*base_graph.unknowns, *overlay.unknowns])
    if not bottlenecks:
        raise LayeredGraphValidationError("resolved graph needs at least one structural or shock bottleneck")
    if not overlay.leverage_shifts:
        raise LayeredGraphValidationError("resolved graph needs at least one event leverage shift")
    if not unknowns:
        raise LayeredGraphValidationError("resolved graph needs at least one explicit unknown")

    resolved = InteractionGraph(
        event_summary=overlay.event_summary,
        nodes=nodes,
        edges=edges,
        bottleneck_nodes=bottlenecks,
        leverage_shifts=_dedupe(overlay.leverage_shifts),
        unknowns=unknowns,
        confidence=round((base_graph.confidence + overlay.confidence) / 2, 3),
    )
    return LayeredGraphArtifacts(
        base_graph=base_graph,
        event_overlay=overlay,
        resolved_graph=resolved,
    )


def base_graph_cache_path(
    companies: Iterable[str],
    language: str,
    company_profile_hash: str,
) -> Path:
    company_scope = "|".join(_normalized_companies(companies))
    return BASE_VALUE_CHAIN_CACHE_DIR / (
        f"{cache_key(company_scope, language, company_profile_hash, BASE_VALUE_CHAIN_CONTRACT_VERSION)}.json"
    )


def event_overlay_cache_path(
    companies: Iterable[str],
    language: str,
    mode: str,
    base_hash: str,
    event_evidence_hash: str,
    event_judgment_hash: str,
    simulation_hash: str,
    comparison_hash: str,
) -> Path:
    company_scope = "|".join(_normalized_companies(companies))
    return EVENT_GRAPH_OVERLAY_CACHE_DIR / (
        f"{cache_key(company_scope, language, mode, base_hash, event_evidence_hash, event_judgment_hash, simulation_hash, comparison_hash, EVENT_GRAPH_OVERLAY_CONTRACT_VERSION)}.json"
    )


def read_base_graph_cache(path: Path) -> BaseValueChainGraph | None:
    return read_cache(path, BaseValueChainGraph, cache_ttl_hours("base_value_chain"))


def read_event_overlay_cache(path: Path) -> EventShockOverlay | None:
    return read_cache(path, EventShockOverlay, cache_ttl_hours("event_graph_overlay"))


def write_base_graph_cache(
    path: Path,
    graph: BaseValueChainGraph,
    dependency_metadata: dict[str, Any],
) -> None:
    write_cache(
        path,
        graph,
        metadata={
            **dependency_metadata,
            "contract_version": BASE_VALUE_CHAIN_CONTRACT_VERSION,
            "artifact_role": "base_value_chain",
            "base_graph_hash": base_graph_hash(graph),
        },
    )


def write_event_overlay_cache(
    path: Path,
    overlay: EventShockOverlay,
    dependency_metadata: dict[str, Any],
) -> None:
    write_cache(
        path,
        overlay,
        metadata={
            **dependency_metadata,
            "contract_version": EVENT_GRAPH_OVERLAY_CONTRACT_VERSION,
            "artifact_role": "event_graph_overlay",
            "base_graph_hash": overlay.base_graph_hash,
        },
    )


def _validate_layer_contract(base_graph: BaseValueChainGraph, overlay: EventShockOverlay) -> None:
    if base_graph_hash(base_graph) != overlay.base_graph_hash:
        raise LayeredGraphValidationError("overlay base_graph_hash does not match the supplied base graph")
    if set(_normalized_companies(base_graph.companies)) != set(_normalized_companies(overlay.companies)):
        raise LayeredGraphValidationError("base graph and overlay company scopes do not match")

    base_node_ids = _unique_ids((node.id for node in base_graph.nodes), "base node")
    added_node_ids = _unique_ids((node.id for node in overlay.added_nodes), "overlay node")
    duplicate_nodes = base_node_ids & added_node_ids
    if duplicate_nodes:
        raise LayeredGraphValidationError(f"overlay node ids already exist in base graph: {sorted(duplicate_nodes)}")
    resolved_node_ids = base_node_ids | added_node_ids

    company_labels = {
        node.label.casefold()
        for node in [*base_graph.nodes, *overlay.added_nodes]
        if node.node_type == "company"
    }
    missing_companies = set(_normalized_companies(base_graph.companies)) - company_labels
    if missing_companies:
        raise LayeredGraphValidationError(f"selected companies are missing company nodes: {sorted(missing_companies)}")

    base_edge_ids = _unique_ids((edge.id for edge in base_graph.edges), "base edge")
    added_edge_ids = _unique_ids((edge.id for edge in overlay.added_edges), "overlay edge")
    _unique_ids((impact.node_id for impact in overlay.node_impacts), "node impact")
    _unique_ids((delta.edge_id for delta in overlay.edge_deltas), "edge delta")
    duplicate_edges = base_edge_ids & added_edge_ids
    if duplicate_edges:
        raise LayeredGraphValidationError(f"overlay edge ids already exist in base graph: {sorted(duplicate_edges)}")

    for edge in [*base_graph.edges, *overlay.added_edges]:
        if edge.source not in resolved_node_ids or edge.target not in resolved_node_ids:
            raise LayeredGraphValidationError(f"edge {edge.id} references an unknown node")
    _require_known_ids((impact.node_id for impact in overlay.node_impacts), resolved_node_ids, "node impact")
    _require_known_ids((delta.edge_id for delta in overlay.edge_deltas), base_edge_ids, "edge delta")
    _require_known_ids(base_graph.structural_bottleneck_nodes, resolved_node_ids, "structural bottleneck")
    _require_known_ids(overlay.shock_bottleneck_nodes, resolved_node_ids, "shock bottleneck")


def _resolved_nodes(
    nodes: Iterable[InteractionNode],
    impacts: dict[str, GraphNodeImpact],
) -> list[InteractionNode]:
    resolved: list[InteractionNode] = []
    for node in nodes:
        impact = impacts.get(node.id)
        if impact is None:
            resolved.append(node)
            continue
        impact_importance = _SEVERITY_IMPORTANCE[impact.severity]
        importance = max(
            (node.importance, impact_importance),
            key=lambda value: _IMPORTANCE_RANK[value],
        )
        resolved.append(
            node.model_copy(
                update={
                    "importance": importance,
                    "summary": f"{node.summary} Event impact: {impact.summary}",
                }
            )
        )
    return resolved


def _resolve_edge(edge: BaseValueChainEdge, delta: GraphEdgeDelta | None) -> InteractionEdge:
    strength_index = _STRENGTH_LEVELS.index(edge.strength)
    rationale = edge.rationale
    if delta is not None:
        strength_index = max(0, min(len(_STRENGTH_LEVELS) - 1, strength_index + delta.strength_delta))
        rationale = f"{rationale} Event impact: {delta.rationale}"
    return InteractionEdge(
        source=edge.source,
        target=edge.target,
        relationship=edge.relationship,
        direction=edge.direction,
        strength=_STRENGTH_LEVELS[strength_index],
        value_flow=edge.value_flow,
        rationale=rationale,
    )


def _normalized_companies(companies: Iterable[str]) -> list[str]:
    return sorted({company.strip().casefold() for company in companies if company.strip()})


def _unique_ids(values: Iterable[str], label: str) -> set[str]:
    items = list(values)
    unique = set(items)
    if len(items) != len(unique):
        raise LayeredGraphValidationError(f"duplicate {label} ids are not allowed")
    return unique


def _require_known_ids(values: Iterable[str], known: set[str], label: str) -> None:
    unknown = set(values) - known
    if unknown:
        raise LayeredGraphValidationError(f"{label} references unknown ids: {sorted(unknown)}")


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))
