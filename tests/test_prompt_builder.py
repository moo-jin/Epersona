from app.core.controller import AppController
from tests.test_formatter import (
    sample_comparison,
    sample_context_bundle,
    sample_interaction_graph,
    sample_round_simulation,
    sample_scenario_branches,
    sample_simulation,
)


class FakePromptBuilder:
    def __init__(self) -> None:
        self.calls = 0

    def build_macro_context(self, scope: str = "global corporate and technology markets", language: str = "default", **kwargs):
        self.calls += 1
        return sample_context_bundle().macro_context

    def build_behavior_framework(self, scenario_type: str, language: str = "default", **kwargs):
        self.calls += 1
        return sample_context_bundle().behavior_framework

    def build_company_profile(self, company_name: str, language: str = "default", **kwargs):
        self.calls += 1
        return sample_context_bundle().company_profile

    def build_event_context(self, company_name: str, event: str, language: str = "default", **kwargs):
        self.calls += 1
        return sample_context_bundle().event_context


class FakeSimulator:
    def __init__(self) -> None:
        self.calls = 0

    def simulate(self, company_name, event, context_bundle, mode="fast", language="default", **kwargs):
        self.calls += 1
        return sample_simulation()


class FakeComparator:
    def __init__(self) -> None:
        self.calls = 0
        self.graph_calls = 0
        self.round_calls = 0
        self.scenario_calls = 0

    def compare(self, event, company_payloads, mode="fast", language="default", **kwargs):
        self.calls += 1
        self.last_payload_count = len(company_payloads)
        return sample_comparison()

    def build_interaction_graph(self, event, company_payloads, comparison, mode="fast", language="default", **kwargs):
        self.graph_calls += 1
        return sample_interaction_graph()

    def simulate_rounds(
        self,
        event,
        company_payloads,
        comparison,
        interaction_graph,
        mode="fast",
        language="default",
        **kwargs,
    ):
        self.round_calls += 1
        return sample_round_simulation()

    def branch_scenarios(
        self,
        event,
        comparison,
        interaction_graph,
        round_simulation,
        mode="fast",
        language="default",
        **kwargs,
    ):
        self.scenario_calls += 1
        return sample_scenario_branches()


def patch_cache_dirs(tmp_path, monkeypatch) -> None:
    import app.core.controller as controller_module
    import app.core.wiki_entities as wiki_entities_module
    import app.utils.file_utils as file_utils_module

    monkeypatch.setattr(file_utils_module, "EVENT_REGISTRY_PATH", tmp_path / "event_registry.json")
    monkeypatch.setattr(wiki_entities_module, "KNOWLEDGE_ROOT", tmp_path / "knowledge")

    monkeypatch.setattr(controller_module, "MACRO_CONTEXT_CACHE_DIR", tmp_path / "macro_contexts")
    monkeypatch.setattr(controller_module, "BEHAVIOR_FRAMEWORK_CACHE_DIR", tmp_path / "behavior_frameworks")
    monkeypatch.setattr(controller_module, "COMPANY_PROFILE_CACHE_DIR", tmp_path / "company_profiles")
    monkeypatch.setattr(controller_module, "EVENT_CONTEXT_CACHE_DIR", tmp_path / "event_contexts")
    monkeypatch.setattr(controller_module, "PROMPT_CACHE_DIR", tmp_path / "prompt_bundles")
    monkeypatch.setattr(controller_module, "SIMULATION_CACHE_DIR", tmp_path / "simulations")
    monkeypatch.setattr(controller_module, "COMPARISON_CACHE_DIR", tmp_path / "comparisons")
    monkeypatch.setattr(controller_module, "INTERACTION_GRAPH_CACHE_DIR", tmp_path / "interaction_graphs")
    monkeypatch.setattr(controller_module, "ROUND_SIMULATION_CACHE_DIR", tmp_path / "round_simulations")
    monkeypatch.setattr(controller_module, "SCENARIO_BRANCH_CACHE_DIR", tmp_path / "scenario_branches")
    monkeypatch.setattr(controller_module, "CLASSIFICATION_CACHE_DIR", tmp_path / "classifications")
    monkeypatch.setattr(controller_module, "CONSENSUS_CACHE_DIR", tmp_path / "consensus_simulations")


def test_controller_runs_with_fakes(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)

    prompt_builder = FakePromptBuilder()
    simulator = FakeSimulator()
    controller = AppController(prompt_builder=prompt_builder, simulator=simulator)

    result = controller.run_simulation(
        company_name="NVIDIA",
        event="HBM shortage",
        bypass_cache=True,
    )

    assert "Corporate Response Simulation Report" in result.markdown_report
    assert result.cache_hit is False
    assert prompt_builder.calls == 4
    assert simulator.calls == 1


def test_controller_runs_multi_company_comparison_with_fakes(tmp_path, monkeypatch) -> None:
    from app.core.schemas import ClusterClassificationResponse, CompanyClassification

    patch_cache_dirs(tmp_path, monkeypatch)
    prompt_builder = FakePromptBuilder()
    simulator = FakeSimulator()
    comparator = FakeComparator()
    controller = AppController(
        prompt_builder=prompt_builder,
        simulator=simulator,
        comparator=comparator,
    )
    # Fake the classification, competitor-link, and ecosystem APIs so no real calls happen.
    from app.core.schemas import CompetitorLinkResponse, EcosystemClusterResponse

    monkeypatch.setattr(
        controller.openai_client,
        "categorize_companies_into_clusters",
        lambda company_names, event, **kwargs: ClusterClassificationResponse(
            classifications={
                name: CompanyClassification(sector="semiconductors_semi_equipment", stage="fabless_design")
                for name in company_names
            }
        ),
    )
    monkeypatch.setattr(
        controller.openai_client,
        "discover_key_competitors",
        lambda **kwargs: CompetitorLinkResponse(competitors=[]),
    )
    monkeypatch.setattr(
        controller.openai_client,
        "discover_ecosystem_clusters",
        lambda **kwargs: EcosystemClusterResponse(clusters=[]),
    )

    result = controller.run_multi_company_comparison(
        company_names=["NVIDIA", "SK hynix"],
        event="HBM shortage",
        bypass_cache=True,
    )

    assert "Multi-Company Scenario Comparison" in result.comparison_markdown
    assert len(result.company_results) == 2
    assert comparator.calls == 1
    assert comparator.graph_calls == 1
    assert comparator.round_calls == 1
    assert comparator.scenario_calls == 1
    assert simulator.calls == 2
