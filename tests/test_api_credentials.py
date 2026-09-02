import pytest

from app.services.openai_client import OpenAIClient
from app.utils.api_credentials import api_key_configuration_error, has_usable_api_key
from app.utils.errors import MissingApiKeyError
from app.web_server import public_run_error, redacted_run_options, safe_monitor_message


@pytest.mark.parametrize(
    "value",
    ["", "your_api_key_here", "YOUR-API-KEY-HERE", "sk-your-api-key-here", "replace_me"],
)
def test_example_or_missing_api_keys_are_rejected(value: str) -> None:
    message = api_key_configuration_error(value)

    assert message
    if value:
        assert value not in message
    assert has_usable_api_key(value) is False


def test_provider_specific_key_formats_remain_supported() -> None:
    assert api_key_configuration_error("provider-token-abc123") is None
    assert has_usable_api_key("provider-token-abc123") is True


def test_openai_client_rejects_example_key_before_building_sdk_client(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "your_api_key_here")
    client = OpenAIClient()

    with pytest.raises(MissingApiKeyError) as raised:
        _ = client.client

    assert "예시 값" in str(raised.value)
    assert "your_api_key_here" not in str(raised.value)


def test_provider_401_is_classified_without_exposing_provider_payload() -> None:
    provider_error = (
        "Error code: 401 - {'error': {'message': 'Incorrect API key provided: "
        "your_api_key_here', 'code': 'invalid_api_key'}}"
    )

    assert OpenAIClient._is_authentication_error(provider_error) is True
    public = public_run_error(Exception(provider_error))
    monitor = safe_monitor_message(provider_error)
    assert "OPENAI_API_KEY" in public
    assert "your_api_key_here" not in public
    assert "your_api_key_here" not in monitor


def test_run_options_redact_access_password() -> None:
    options = redacted_run_options({"event": "HBM shortage", "access_password": "judge-secret"})

    assert options["event"] == "HBM shortage"
    assert options["access_password"] == "[redacted]"
    assert "judge-secret" not in str(options)
