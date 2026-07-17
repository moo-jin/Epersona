import pytest

from app.core import layered_graph
from app.core.layered_graph import (
    LayeredGraphValidationError,
    base_graph_cache_path,
    base_graph_hash,
    event_overlay_cache_path,
    read_base_graph_cache,
    read_event_overlay_cache,
    resolve_layered_graph,
    write_base_graph_cache,
    write_event_overlay_cache,
)
from app.core.schemas import (
    BaseValueChainEdge,
    BaseValueChainGraph,
    EventShockOverlay,
    GraphEdgeDelta,
    GraphNodeImpact,
    InteractionNode,
)
from app.utils import file_utils
from tests.test_formatter import sample_interaction_graph


def sample_base_graph() -> BaseValueChainGraph:
    return BaseValueChainGraph(
        graph_scope="AI accelerator memory value chain",
        companies=["NVIDIA", "SK hynix"],
        nodes=[
            InteractionNode(
                id="nvidia",
                label="NVIDIA",
                node_type="company",
                value_chain_stage="core",
                importance="high",
                summary="AI accelerator platform provider.",
            ),
            InteractionNode(
                id="sk_hynix",
                label="SK hynix",
                node_type="company",
                value_chain_stage="upstream",
                importance="high",
                summary="HBM supplier.",
            ),
            InteractionNode(
                id="hbm",
                label="HBM",
                node_type="resource",
                value_chain_stage="resource",
                importance="high",
                summary="High-bandwidth memory capacity.",
            ),
        ],
        edges=[
            BaseValueChainEdge(
                id="nvidia_depends_on_sk",
                source="nvidia",
                target="sk_hynix",
                relationship="depends_on",
                strength="medium",
                value_flow="capacity",
                rationale="NVIDIA depends on memory suppliers.",
                confidence=0.88,
            ),
            BaseValueChainEdge(
                id="sk_depends_on_hbm_capacity",
                source="sk_hynix",
                target="hbm",
                relationship="depends_on",
                strength="high",
                value_flow="capacity",
                rationale="HBM capacity constrains supply.",
                confidence=0.90,
            ),
        ],
        structural_bottleneck_nodes=["hbm"],
        unknowns=["Long-term capacity expansion timing."],
        confidence=0.84,
    )


def sample_overlay(base: BaseValueChainGraph) -> EventShockOverlay:
    return EventShockOverlay(
        event_summary="HBM shortage intensifies while AI GPU demand stays strong.",
        companies=["SK hynix", "NVIDIA"],
        base_graph_hash=base_graph_hash(base),
        node_impacts=[
            GraphNodeImpact(
                node_id="nvidia",
                direction="negative",
                severity="high",
                summary="GPU shipments face memory allocation pressure.",
            )
        ],
        edge_deltas=[
            GraphEdgeDelta(
                edge_id="nvidia_depends_on_sk",
                strength_delta=1,
                rationale="Scarce HBM makes the dependency more consequential.",
            )
        ],
        added_nodes=[
            InteractionNode(
                id="cloud_buyers",
                label="Cloud buyers",
                node_type="customer",
                value_chain_stage="downstream",
                importance="high",
                summary="Large AI infrastructure customers.",
            )
        ],
        added_edges=[
            BaseValueChainEdge(
                id="cloud_demand_pressures_nvidia",
                source="cloud_buyers",
                target="nvidia",
                relationship="pressures",
                strength="high",
                value_flow="demand",
                rationale="Cloud demand raises delivery pressure.",
                confidence=0.80,
            )
        ],
        shock_bottleneck_nodes=["sk_hynix"],
        leverage_shifts=["HBM suppliers gain bargaining power."],
        unknowns=["Exact customer allocation terms."],
        confidence=0.76,
    )


def test_layered_graph_merge_preserves_base_and_resolves_event_changes() -> None:
    base = sample_base_graph()
    original_base = base.model_dump(mode="json")
    overlay = sample_overlay(base)

    artifacts = resolve_layered_graph(base, overlay)
    resolved = artifacts.resolved_graph

    assert base.model_dump(mode="json") == original_base
    assert {node.id for node in resolved.nodes} == {"nvidia", "sk_hynix", "hbm", "cloud_buyers"}
    nvidia = next(node for node in resolved.nodes if node.id == "nvidia")
    assert "Event impact:" in nvidia.summary
    dependency = next(edge for edge in resolved.edges if edge.source == "nvidia" and edge.target == "sk_hynix")
    assert dependency.strength == "high"
    assert resolved.bottleneck_nodes == ["hbm", "sk_hynix"]
    assert resolved.confidence == 0.8


def test_layered_graph_rejects_hash_mismatch_and_unknown_references() -> None:
    base = sample_base_graph()
    wrong_hash = sample_overlay(base).model_copy(update={"base_graph_hash": "wrong"})
    with pytest.raises(LayeredGraphValidationError, match="base_graph_hash"):
        resolve_layered_graph(base, wrong_hash)

    unknown_node = sample_overlay(base).model_copy(
        update={
            "node_impacts": [
                GraphNodeImpact(
                    node_id="missing",
                    direction="negative",
                    severity="high",
                    summary="Unknown node.",
                )
            ]
        }
    )
    with pytest.raises(LayeredGraphValidationError, match="unknown ids"):
        resolve_layered_graph(base, unknown_node)


def test_layered_graph_caches_are_independent_and_dependency_keyed(tmp_path, monkeypatch) -> None:
    base_dir = tmp_path / "base_value_chains"
    overlay_dir = tmp_path / "event_graph_overlays"
    legacy_dir = tmp_path / "interaction_graphs"
    monkeypatch.setattr(file_utils, "BASE_VALUE_CHAIN_CACHE_DIR", base_dir)
    monkeypatch.setattr(file_utils, "EVENT_GRAPH_OVERLAY_CACHE_DIR", overlay_dir)
    monkeypatch.setattr(file_utils, "INTERACTION_GRAPH_CACHE_DIR", legacy_dir)
    monkeypatch.setattr(layered_graph, "BASE_VALUE_CHAIN_CACHE_DIR", base_dir)
    monkeypatch.setattr(layered_graph, "EVENT_GRAPH_OVERLAY_CACHE_DIR", overlay_dir)
    base = sample_base_graph()
    overlay = sample_overlay(base)

    base_path = base_graph_cache_path(["SK hynix", "NVIDIA"], "default", "profiles-a")
    same_base_path = base_graph_cache_path(["NVIDIA", "SK hynix"], "default", "profiles-a")
    changed_base_path = base_graph_cache_path(["NVIDIA", "SK hynix"], "default", "profiles-b")
    assert base_path == same_base_path
    assert base_path != changed_base_path

    overlay_path = event_overlay_cache_path(
        ["NVIDIA", "SK hynix"],
        "default",
        "fast",
        base_graph_hash(base),
        "evidence-a",
        "judgment-a",
        "simulations-a",
        "comparison-a",
    )
    changed_overlay_path = event_overlay_cache_path(
        ["NVIDIA", "SK hynix"],
        "default",
        "fast",
        base_graph_hash(base),
        "evidence-b",
        "judgment-a",
        "simulations-a",
        "comparison-a",
    )
    assert overlay_path != changed_overlay_path

    write_base_graph_cache(base_path, base, {"companies": base.companies, "company_profile_hash": "profiles-a"})
    write_event_overlay_cache(
        overlay_path,
        overlay,
        {"companies": overlay.companies, "event_evidence_hash": "evidence-a"},
    )
    file_utils.write_cache(legacy_dir / "legacy.json", sample_interaction_graph())

    assert read_base_graph_cache(base_path) == base
    assert read_event_overlay_cache(overlay_path) == overlay
    assert base_path.parent != overlay_path.parent
    visible_types = {
        entry["cache_type"]
        for entry in file_utils.list_cache_entries()
        if entry["cache_type"] in {"interaction_graph", "base_value_chain", "event_graph_overlay"}
    }
    assert visible_types == {"interaction_graph", "base_value_chain", "event_graph_overlay"}


def test_controller_builds_interaction_graph_from_layers_with_cache_and_fallback(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from app.core.controller import AppController
    from tests.test_formatter import sample_comparison, sample_context_bundle, sample_simulation

    base_dir = tmp_path / "base_value_chains"
    overlay_dir = tmp_path / "event_graph_overlays"
    monkeypatch.setattr(layered_graph, "BASE_VALUE_CHAIN_CACHE_DIR", base_dir)
    monkeypatch.setattr(layered_graph, "EVENT_GRAPH_OVERLAY_CACHE_DIR", overlay_dir)

    controller = AppController()
    calls = {"base": 0, "overlay": 0}

    class StubComparator:
        def build_base_value_chain(self, **kwargs):
            calls["base"] += 1
            return sample_base_graph()

        def build_event_shock_overlay(self, **kwargs):
            calls["overlay"] += 1
            return sample_overlay(kwargs["base_graph"])

    controller.comparator = StubComparator()
    company_results = [
        SimpleNamespace(context_bundle=sample_context_bundle(), simulation=sample_simulation()),
        SimpleNamespace(context_bundle=sample_context_bundle(), simulation=sample_simulation()),
    ]
    kwargs = dict(
        companies=["NVIDIA", "SK hynix"],
        event="HBM shortage intensifies.",
        company_results=company_results,
        comparison=sample_comparison(),
        mode="fast",
        language="default",
        bypass_cache=False,
        request_metadata={},
        status=lambda message: None,
        monitor_callback=None,
        stream_api_output=False,
        cancel_event=None,
    )

    graph = controller._build_layered_interaction_graph(**kwargs)
    assert graph is not None
    assert calls == {"base": 1, "overlay": 1}
    assert any(node.id == "cloud_buyers" for node in graph.nodes)

    cached_graph = controller._build_layered_interaction_graph(**kwargs)
    assert cached_graph is not None
    assert calls == {"base": 1, "overlay": 1}

    class BrokenComparator(StubComparator):
        def build_event_shock_overlay(self, **kwargs):
            overlay = sample_overlay(kwargs["base_graph"])
            broken_impact = overlay.node_impacts[0].model_copy(update={"node_id": "missing_node"})
            return overlay.model_copy(update={"node_impacts": [broken_impact]})

    controller.comparator = BrokenComparator()
    fallback_kwargs = dict(kwargs, bypass_cache=True)
    assert controller._build_layered_interaction_graph(**fallback_kwargs) is None
