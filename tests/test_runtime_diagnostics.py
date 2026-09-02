from app.utils.runtime_diagnostics import collect_runtime_diagnostics


def test_runtime_diagnostics_redacts_openai_key(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")

    diagnostics = collect_runtime_diagnostics()

    assert diagnostics["openai_api_key_configured"] is True
    assert "sk-test-secret" not in str(diagnostics)
    assert "python_executable" in diagnostics
    assert "openai_installed" in diagnostics


def test_runtime_diagnostics_does_not_accept_example_key(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "your_api_key_here")

    diagnostics = collect_runtime_diagnostics()

    assert diagnostics["openai_api_key_configured"] is False
    assert "your_api_key_here" not in str(diagnostics)
