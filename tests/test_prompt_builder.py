from app.core.controller import AppController
from app.core.cache_reuse import build_scenario_signature, cache_request_metadata
from app.core.schemas import EvidenceItem
from app.utils import file_utils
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
        self.event_reuse_references = []
        self.event_judgment_calls = 0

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
        self.event_reuse_references.append(kwargs.get("reuse_reference"))
        return sample_context_bundle().event_context

    def build_event_judgment(self, company_name: str, event: str, evidence, language: str = "default", **kwargs):
        self.calls += 1
        self.event_judgment_calls += 1
        return sample_context_bundle().event_context.to_judgment()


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
        assert len(company_payloads) == 2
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

    directories = {
        "MACRO_CONTEXT_CACHE_DIR": "macro_contexts",
        "BEHAVIOR_FRAMEWORK_CACHE_DIR": "behavior_frameworks",
        "COMPANY_PROFILE_CACHE_DIR": "company_profiles",
        "EVENT_CONTEXT_CACHE_DIR": "event_contexts",
        "EVENT_EVIDENCE_CACHE_DIR": "event_evidence",
        "EVENT_JUDGMENT_CACHE_DIR": "event_judgments",
        "PROMPT_CACHE_DIR": "prompt_bundles",
        "SIMULATION_CACHE_DIR": "simulations",
        "COMPARISON_CACHE_DIR": "comparisons",
        "INTERACTION_GRAPH_CACHE_DIR": "interaction_graphs",
        "BASE_VALUE_CHAIN_CACHE_DIR": "base_value_chains",
        "EVENT_GRAPH_OVERLAY_CACHE_DIR": "event_graph_overlays",
        "ROUND_SIMULATION_CACHE_DIR": "round_simulations",
        "SCENARIO_BRANCH_CACHE_DIR": "scenario_branches",
    }
    for attribute, directory in directories.items():
        path = tmp_path / directory
        if hasattr(controller_module, attribute):
            monkeypatch.setattr(controller_module, attribute, path)
        monkeypatch.setattr(file_utils, attribute, path)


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
    assert result.reuse_shadow_report is not None
    assert result.reuse_shadow_report.signature.scenario_type == "supply constraint"
    assert prompt_builder.calls == 4
    assert simulator.calls == 1
    assert len(list((tmp_path / "event_evidence").glob("*.json"))) == 1
    assert len(list((tmp_path / "event_judgments").glob("*.json"))) == 1
    assert not list((tmp_path / "event_contexts").glob("*.json"))
    evidence_payload = file_utils.read_json(next((tmp_path / "event_evidence").glob("*.json")))["payload"]
    judgment_payload = file_utils.read_json(next((tmp_path / "event_judgments").glob("*.json")))["payload"]
    assert set(evidence_payload) == {"company_name", "event_summary", "affected_segments", "evidence_summary"}
    assert set(judgment_payload) == {"company_name", "pressure_points", "likely_constraints", "unknowns"}
    simulation_cache = next((tmp_path / "simulations").glob("*.json"))
    metadata = file_utils.read_json(simulation_cache)["metadata"]
    assert metadata["request_signature"]["scenario_type"] == "supply constraint"
    assert metadata["companies"] == ["NVIDIA"]


def test_controller_runs_multi_company_comparison_with_fakes(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    prompt_builder = FakePromptBuilder()
    simulator = FakeSimulator()
    comparator = FakeComparator()
    controller = AppController(
        prompt_builder=prompt_builder,
        simulator=simulator,
        comparator=comparator,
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
    assert result.reuse_shadow_report is not None
    assert result.reuse_shadow_report.signature.companies == ["NVIDIA", "SK hynix"]


def test_controller_applies_semantic_hard_event_context_reuse(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    monkeypatch.setenv("SEMANTIC_CACHE_REUSE", "true")
    original_event = "HBM supply shortage worsens while AI GPU demand from cloud providers remains strong."
    signature = build_scenario_signature(original_event, ["NVIDIA"])
    file_utils.write_cache(
        tmp_path / "event_contexts" / "semantic-source.json",
        sample_context_bundle().event_context,
        metadata=cache_request_metadata(signature),
    )
    prompt_builder = FakePromptBuilder()
    simulator = FakeSimulator()
    controller = AppController(prompt_builder=prompt_builder, simulator=simulator)

    result = controller.run_simulation(
        company_name="NVIDIA",
        event="AI GPU demand stays strong as HBM supply constraints intensify.",
    )

    assert prompt_builder.calls == 4
    assert prompt_builder.event_judgment_calls == 1
    assert prompt_builder.event_reuse_references == []
    assert len(result.reuse_applications) == 1
    assert result.reuse_applications[0].action == "semantic_hard"
    assert result.reuse_applications[0].source_filename == "semantic-source.json"
    assert result.reuse_applications[0].cache_type == "event_evidence"


def test_controller_applies_only_whitelisted_warm_event_reference(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    monkeypatch.setenv("SEMANTIC_CACHE_REUSE", "true")
    original_event = "HBM supply shortage worsens while AI GPU demand remains strong."
    signature = build_scenario_signature(original_event, ["NVIDIA"])
    cached_event_context = sample_context_bundle().event_context.model_copy(
        update={
            "evidence_summary": [
                EvidenceItem(
                    claim="HBM availability is constrained.",
                    source_title="Test source",
                    source_url="https://example.com/hbm",
                    relevance="high",
                )
            ]
        }
    )
    file_utils.write_cache(
        tmp_path / "event_contexts" / "warm-source.json",
        cached_event_context,
        metadata=cache_request_metadata(signature),
    )
    prompt_builder = FakePromptBuilder()
    controller = AppController(prompt_builder=prompt_builder, simulator=FakeSimulator())

    result = controller.run_simulation(
        company_name="NVIDIA",
        event="HBM supply constraints ease while AI GPU demand remains strong.",
    )

    reference = prompt_builder.event_reuse_references[0]
    assert set(reference["reusable_fields"]) == {"affected_segments", "evidence_summary"}
    assert "pressure_points" not in reference["reusable_fields"]
    assert "likely_constraints" not in reference["reusable_fields"]
    assert result.reuse_applications[0].action == "warm_reference"


def test_controller_can_disable_semantic_reuse(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    monkeypatch.setenv("SEMANTIC_CACHE_REUSE", "false")
    original_event = "HBM supply shortage worsens while AI GPU demand remains strong."
    signature = build_scenario_signature(original_event, ["NVIDIA"])
    file_utils.write_cache(
        tmp_path / "event_contexts" / "disabled-source.json",
        sample_context_bundle().event_context,
        metadata=cache_request_metadata(signature),
    )
    prompt_builder = FakePromptBuilder()
    controller = AppController(prompt_builder=prompt_builder, simulator=FakeSimulator())

    result = controller.run_simulation(
        company_name="NVIDIA",
        event="AI GPU demand stays strong as HBM supply constraints intensify.",
    )

    event_decision = next(
        item
        for item in result.reuse_shadow_report.decisions
        if item.cache_type == "event_evidence"
    )
    assert prompt_builder.calls == 4
    assert prompt_builder.event_reuse_references == [None]
    assert event_decision.application == "disabled"
    assert result.reuse_applications == []


def test_controller_regenerates_only_judgment_when_evidence_cache_survives(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    event = "HBM shortage"
    first_builder = FakePromptBuilder()
    first_controller = AppController(prompt_builder=first_builder, simulator=FakeSimulator())
    first_controller.run_simulation(company_name="NVIDIA", event=event)

    judgment_file = next((tmp_path / "event_judgments").glob("*.json"))
    judgment_file.unlink()

    second_builder = FakePromptBuilder()
    second_controller = AppController(prompt_builder=second_builder, simulator=FakeSimulator())
    second_controller.run_simulation(company_name="NVIDIA", event=event)

    assert second_builder.calls == 1
    assert second_builder.event_judgment_calls == 1
    assert second_builder.event_reuse_references == []


def test_controller_migrates_exact_legacy_event_context_without_event_ai_call(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    company = "NVIDIA"
    event = "HBM shortage"
    legacy_path = tmp_path / "event_contexts" / f"{file_utils.cache_key(company, event, 'default')}.json"
    file_utils.write_cache(legacy_path, sample_context_bundle().event_context)
    prompt_builder = FakePromptBuilder()
    controller = AppController(prompt_builder=prompt_builder, simulator=FakeSimulator())

    controller.run_simulation(company_name=company, event=event)

    assert prompt_builder.calls == 3
    assert prompt_builder.event_judgment_calls == 0
    assert len(list((tmp_path / "event_evidence").glob("*.json"))) == 1
    assert len(list((tmp_path / "event_judgments").glob("*.json"))) == 1


def test_exact_repeat_reuses_both_event_layers_without_prompt_calls(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    event = "HBM shortage"
    first_builder = FakePromptBuilder()
    AppController(prompt_builder=first_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )

    second_builder = FakePromptBuilder()
    result = AppController(prompt_builder=second_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )

    assert first_builder.calls == 4
    assert second_builder.calls == 0
    assert result.cache_hit is True


def test_evidence_hash_change_invalidates_only_event_judgment(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    event = "HBM shortage"
    AppController(prompt_builder=FakePromptBuilder(), simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )
    evidence_file = next((tmp_path / "event_evidence").glob("*.json"))
    evidence_cache = file_utils.read_json(evidence_file)
    evidence_cache["payload"]["affected_segments"].append("Networking")
    file_utils.write_json(evidence_file, evidence_cache)

    second_builder = FakePromptBuilder()
    AppController(prompt_builder=second_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )

    assert second_builder.calls == 1
    assert second_builder.event_judgment_calls == 1
    assert len(list((tmp_path / "event_judgments").glob("*.json"))) == 2


def test_corrupt_event_evidence_is_treated_as_cache_miss(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    event = "HBM shortage"
    AppController(prompt_builder=FakePromptBuilder(), simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )
    evidence_file = next((tmp_path / "event_evidence").glob("*.json"))
    evidence_file.write_text('{"created_at":', encoding="utf-8")

    second_builder = FakePromptBuilder()
    AppController(prompt_builder=second_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=event,
    )

    assert second_builder.calls == 1
    assert second_builder.event_reuse_references == [None]
    assert second_builder.event_judgment_calls == 0


def test_realistic_semantic_hard_repeat_skips_research_and_regenerates_judgment_only(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    first_event = "HBM supply shortage worsens while AI GPU demand from cloud providers remains strong."
    second_event = "AI GPU demand stays strong as HBM supply constraints intensify."
    AppController(prompt_builder=FakePromptBuilder(), simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=first_event,
    )

    second_builder = FakePromptBuilder()
    result = AppController(prompt_builder=second_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=second_event,
    )

    assert second_builder.calls == 1
    assert second_builder.event_judgment_calls == 1
    assert second_builder.event_reuse_references == []
    assert result.reuse_applications[0].action == "semantic_hard"


def test_realistic_warm_repeat_uses_reference_but_refreshes_event_layers(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    first_event = "HBM supply shortage worsens while AI GPU demand remains strong."
    second_event = "HBM supply constraints ease while AI GPU demand remains strong."
    AppController(prompt_builder=FakePromptBuilder(), simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=first_event,
    )

    second_builder = FakePromptBuilder()
    result = AppController(prompt_builder=second_builder, simulator=FakeSimulator()).run_simulation(
        company_name="NVIDIA",
        event=second_event,
    )

    assert second_builder.calls == 1
    assert second_builder.event_judgment_calls == 0
    assert second_builder.event_reuse_references[0] is not None
    assert result.reuse_applications[0].action == "warm_reference"
