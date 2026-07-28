from app.services.openai_client import OpenAIClient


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


def test_rate_limit_info_parses_groq_try_again_pattern() -> None:
    groq_429 = (
        "Error code: 429 - {'error': {'message': 'Rate limit reached for model. "
        "Please try again in 7.66s', 'code': 'rate_limit_exceeded'}}"
    )
    is_rate_limit, is_daily, delay = OpenAIClient._rate_limit_info(groq_429)
    assert is_rate_limit is True
    assert is_daily is False
    assert delay == 7.66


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
