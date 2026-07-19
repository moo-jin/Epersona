from app.services.openai_client import OpenAIClient


def test_default_configuration_uses_responses_style(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_STYLE", raising=False)
    monkeypatch.setenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview")

    client = OpenAIClient()
    assert client.api_style == "responses"
    assert client.base_url == ""
    assert client.web_search_tool == "web_search_preview"


def test_base_url_switches_to_chat_style_and_disables_web_search(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    monkeypatch.delenv("OPENAI_API_STYLE", raising=False)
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
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_API_STYLE", "chat")

    client = OpenAIClient()
    assert client.api_style == "chat"
    assert client.base_url == ""
    assert client.web_search_tool == ""
