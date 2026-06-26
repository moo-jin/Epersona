from app.core.controller import AppController
from tests.test_formatter import sample_prompt_bundle, sample_simulation


class FakePromptBuilder:
    def __init__(self) -> None:
        self.calls = 0

    def build(self, company_name: str, event: str, language: str = "default", **kwargs):
        self.calls += 1
        return sample_prompt_bundle()


class FakeSimulator:
    def __init__(self) -> None:
        self.calls = 0

    def simulate(self, company_name, event, prompt_bundle, mode="fast", language="default", **kwargs):
        self.calls += 1
        return sample_simulation()


def test_controller_runs_with_fakes() -> None:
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
    assert prompt_builder.calls == 1
    assert simulator.calls == 1
