from types import SimpleNamespace

from app.core.controller import AppController
from tests.test_formatter import sample_context_bundle, sample_simulation


def test_compact_company_payload_drops_shared_context_and_urls() -> None:
    result = SimpleNamespace(context_bundle=sample_context_bundle(), simulation=sample_simulation())
    payload = AppController._compact_company_prompt_payload(result)

    bundle = payload["context_bundle"]
    assert payload["company"] == sample_simulation().company
    assert "macro_context" not in bundle
    assert "behavior_framework" not in bundle
    assert "source_url" not in str(payload)
    assert bundle["company_profile"]["business_model"]
    assert "financial_signals" in bundle["company_profile"]
    assert isinstance(bundle["event_context"]["evidence_claims"], list)
    assert payload["simulation"]["company"] == sample_simulation().company


def test_actor_briefing_reads_compact_payload() -> None:
    from app.core.comparator import ComparisonSynthesizer

    result = SimpleNamespace(context_bundle=sample_context_bundle(), simulation=sample_simulation())
    payload = AppController._compact_company_prompt_payload(result)
    briefing = ComparisonSynthesizer._actor_briefing(payload)
    assert briefing["business_model"]
    assert briefing["core_assumption"]
