import json

from app.services.openai_client import OpenAIClient


def test_default_configuration_uses_responses_style(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_STYLE", "")
    monkeypatch.setenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview")

    client = OpenAIClient()
    assert client.api_style == "responses"
    assert client.base_url == ""
    assert client.web_search_tool == "web_search_preview"


def test_base_url_switches_to_chat_style_and_disables_web_search(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    monkeypatch.setenv("OPENAI_API_STYLE", "")
    monkeypatch.setenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview")

    client = OpenAIClient()
    assert client.api_style == "chat"
    assert client.base_url.startswith("https://generativelanguage.googleapis.com")
    assert client.web_search_tool == ""


def test_explicit_style_overrides_base_url_inference(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("OPENAI_API_STYLE", "responses")

    client = OpenAIClient()
    assert client.api_style == "responses"


def test_chat_style_without_base_url_stays_on_openai(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_STYLE", "chat")

    client = OpenAIClient()
    assert client.api_style == "chat"
    assert client.base_url == ""
    assert client.web_search_tool == ""


def test_rate_limit_info_classifies_daily_quota() -> None:
    daily_error = (
        "Error code: 429 - RESOURCE_EXHAUSTED. Quota exceeded for metric "
        "generate_content_free_tier_requests, limit: 20. quotaId: "
        "'GenerateRequestsPerDayPerProjectPerModel-FreeTier'. Please retry in 9.514715875s."
    )
    is_rate_limit, is_daily, delay = OpenAIClient._rate_limit_info(daily_error)
    assert is_rate_limit is True
    assert is_daily is True
    assert delay == 9.514715875


def test_rate_limit_info_classifies_per_minute_limit() -> None:
    minute_error = (
        "Error code: 429 - RESOURCE_EXHAUSTED. quotaId: "
        "'GenerateRequestsPerMinutePerProjectPerModel-FreeTier'. 'retryDelay': '12s'"
    )
    is_rate_limit, is_daily, delay = OpenAIClient._rate_limit_info(minute_error)
    assert is_rate_limit is True
    assert is_daily is False
    assert delay == 12.0


def test_rate_limit_info_ignores_other_errors() -> None:
    assert OpenAIClient._rate_limit_info("Error code: 404 - model not found") == (False, False, 0.0)


def test_request_too_large_is_classified() -> None:
    groq_413 = (
        "Error code: 413 - {'error': {'message': 'Request too large for model `llama-3.3-70b-versatile` "
        "on tokens per minute (TPM): Limit 12000, Requested 12267', 'type': 'tokens', "
        "'code': 'rate_limit_exceeded'}}"
    )
    assert OpenAIClient._is_request_too_large(groq_413) is True
    assert OpenAIClient._is_request_too_large("Error code: 429 - rate limit") is False


def test_rate_limit_info_parses_groq_try_again_pattern() -> None:
    groq_429 = (
        "Error code: 429 - {'error': {'message': 'Rate limit reached for model. "
        "Please try again in 7.66s', 'code': 'rate_limit_exceeded'}}"
    )
    is_rate_limit, is_daily, delay = OpenAIClient._rate_limit_info(groq_429)
    assert is_rate_limit is True
    assert is_daily is False
    assert delay == 7.66


def test_strip_schema_titles_removes_only_titles() -> None:
    schema = {
        "title": "SimulationResponse",
        "type": "object",
        "properties": {
            "company": {"title": "Company", "type": "string"},
            "items": {"type": "array", "items": {"title": "Item", "type": "string"}},
        },
    }
    stripped = OpenAIClient._strip_schema_titles(schema)
    assert "title" not in json.dumps(stripped)
    assert stripped["properties"]["company"]["type"] == "string"
    assert stripped["properties"]["items"]["items"]["type"] == "string"


def test_billing_exhaustion_is_never_retried():
    """A 429 from an empty account must fail fast, not wait-and-retry per call."""
    from app.services.openai_client import OpenAIClient

    credit = (
        "Error code: 429 - {'error': {'message': 'You have no credits remaining. "
        "Add credits to continue using the API at "
        "https://platform.openai.com/settings/organization/billing/.', "
        "'type': 'insufficient_quota', 'code': 'credit_balance_exhausted'}}"
    )
    is_rate_limit, unrecoverable, _ = OpenAIClient._rate_limit_info(credit)
    assert is_rate_limit and unrecoverable

    # A genuine per-minute throttle still retries.
    throttle = "Error code: 429 - {'error': {'message': 'Rate limit reached. Try again in 20s'}}"
    is_rate_limit, unrecoverable, delay = OpenAIClient._rate_limit_info(throttle)
    assert is_rate_limit and not unrecoverable and delay == 20.0

    # A daily cap still fails fast.
    daily = "Error code: 429 - {'error': {'message': 'Limit reached on tokens per day (TPD)'}}"
    assert OpenAIClient._rate_limit_info(daily)[1] is True
