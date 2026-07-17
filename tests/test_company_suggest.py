from app.core import company_suggest
from app.core.company_suggest import DEFAULT_PRESET_COMPANIES, known_companies, suggest_companies


def test_suggests_companies_mentioned_in_korean_with_particles() -> None:
    suggestions = suggest_companies(
        "엔비디아가 HBM 확보를 위해 SK하이닉스와 삼성전자에 선급금을 제안했다.",
        known=DEFAULT_PRESET_COMPANIES,
    )
    assert suggestions == ["NVIDIA", "SK hynix", "Samsung Electronics"]


def test_latin_aliases_match_on_word_boundaries_only() -> None:
    assert suggest_companies("Apple launches a new iPhone.", known=DEFAULT_PRESET_COMPANIES) == ["Apple"]
    assert suggest_companies("Pineapple juice demand rises.", known=DEFAULT_PRESET_COMPANIES) == []
    assert suggest_companies("TSMC and Google expand capex.", known=DEFAULT_PRESET_COMPANIES) == [
        "TSMC",
        "Google",
    ]


def test_empty_or_unrelated_event_returns_no_suggestions() -> None:
    assert suggest_companies("", known=DEFAULT_PRESET_COMPANIES) == []
    assert suggest_companies("Oil prices decline sharply.", known=DEFAULT_PRESET_COMPANIES) == []


def test_known_companies_merges_profile_cache_entries(monkeypatch) -> None:
    monkeypatch.setattr(
        company_suggest,
        "list_cache_entries",
        lambda: [
            {
                "cache_type": "company_profile",
                "cache_state": "active",
                "candidate_companies": ["Tesla", "nvidia"],
            },
            {
                "cache_type": "company_profile",
                "cache_state": "archived",
                "candidate_companies": ["Intel"],
            },
        ],
    )
    known = known_companies()
    assert known[: len(DEFAULT_PRESET_COMPANIES)] == DEFAULT_PRESET_COMPANIES
    assert "Tesla" in known
    assert "Intel" not in known
    assert known.count("NVIDIA") == 1
    assert "nvidia" not in known


def test_cached_non_preset_company_is_suggested_when_mentioned() -> None:
    suggestions = suggest_companies(
        "Tesla cuts prices while NVIDIA raises them.",
        known=[*DEFAULT_PRESET_COMPANIES, "Tesla"],
    )
    assert suggestions == ["NVIDIA", "Tesla"]
