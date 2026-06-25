import pytest
from pydantic import ValidationError

from tests.test_formatter import sample_simulation


def test_simulation_response_accepts_valid_payload() -> None:
    simulation = sample_simulation()

    assert simulation.company == "NVIDIA"
    assert simulation.overall_confidence == 0.71


def test_simulation_response_rejects_empty_action_sections() -> None:
    payload = sample_simulation().model_dump()
    payload["immediate_response"] = []

    with pytest.raises(ValidationError):
        type(sample_simulation()).model_validate(payload)
