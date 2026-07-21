from types import SimpleNamespace

from app.core.controller import AppController
from tests.test_formatter import sample_context_bundle, sample_simulation


def test_compact_company_payload_drops_shared_context_and_urls() -> None:
    result = SimpleNamespace(context_bundle=sample_context_bundle(), simulation=sample_simulation())
    payload = AppController._compact_company_prompt_payload(result)

    assert payload["company"] == "NVIDIA"
    assert "macro_context" not in str(payload.keys())
    assert "behavior_framework" not in str(payload.keys())
    assert "source_url" not in str(payload)
    assert payload["simulation"]["company"] == "NVIDIA"
    assert payload["event_context"]["event_summary"]
    assert isinstance(payload["event_context"]["evidence_claims"], list)


def test_compact_profile_payload_excludes_evidence() -> None:
    bundle = sample_context_bundle()
    compact = AppController._compact_profile_payload(bundle.company_profile)
    assert compact["company_name"] == bundle.company_profile.company_name
    assert "evidence_summary" not in compact
