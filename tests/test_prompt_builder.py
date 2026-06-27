from app.core.controller import AppController
from tests.test_formatter import sample_context_bundle, sample_simulation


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


def test_controller_runs_with_fakes(tmp_path, monkeypatch) -> None:
    import app.core.controller as controller_module

    monkeypatch.setattr(controller_module, "MACRO_CONTEXT_CACHE_DIR", tmp_path / "macro_contexts")
    monkeypatch.setattr(controller_module, "BEHAVIOR_FRAMEWORK_CACHE_DIR", tmp_path / "behavior_frameworks")
    monkeypatch.setattr(controller_module, "COMPANY_PROFILE_CACHE_DIR", tmp_path / "company_profiles")
    monkeypatch.setattr(controller_module, "EVENT_CONTEXT_CACHE_DIR", tmp_path / "event_contexts")
    monkeypatch.setattr(controller_module, "PROMPT_CACHE_DIR", tmp_path / "prompt_bundles")
    monkeypatch.setattr(controller_module, "SIMULATION_CACHE_DIR", tmp_path / "simulations")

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
