"""_normalize_company_names: exact, legal-suffix, and acronym-vs-full-name dedup.

Regression for the 2026-08-16 "중국의 대만 침공" run, where discovery
returned both "TSMC" and "Taiwan Semiconductor Manufacturing Company" as if
they were two different actors — doubling the simulation cost and producing
two contradictory-looking outlook nodes for the same real company.
"""
from __future__ import annotations

from app.core.controller import AppController


def normalize(names: list[str]) -> list[str]:
    return AppController._normalize_company_names(names)


def test_exact_duplicate_case_insensitive():
    assert normalize(["NVIDIA", "nvidia", "NVIDIA"]) == ["NVIDIA"]


def test_acronym_vs_full_legal_name():
    result = normalize(["TSMC", "Foxconn", "Taiwan Semiconductor Manufacturing Company", "ASML"])
    assert result == ["TSMC", "Foxconn", "ASML"]


def test_acronym_vs_full_legal_name_reverse_order():
    # Whichever form discovery listed first is the one that survives.
    result = normalize(["Taiwan Semiconductor Manufacturing Company", "TSMC", "ASML"])
    assert result == ["Taiwan Semiconductor Manufacturing Company", "ASML"]


def test_legal_suffix_variant_collapses():
    result = normalize(["SK hynix", "SK Hynix Inc.", "Samsung Electronics"])
    assert result == ["SK hynix", "Samsung Electronics"]


def test_distinct_sister_companies_are_kept_separate():
    # Sharing a parent brand name is not the same company — must not collapse.
    result = normalize(["Samsung Electronics", "Samsung C&T", "Samsung SDI"])
    assert result == ["Samsung Electronics", "Samsung C&T", "Samsung SDI"]


def test_short_names_are_not_falsely_treated_as_acronyms():
    # Single-word / short names must not spuriously match unrelated 2-6 letter tokens.
    result = normalize(["AMD", "ASE", "ASML", "Apple"])
    assert result == ["AMD", "ASE", "ASML", "Apple"]


def test_blank_and_whitespace_only_entries_are_dropped():
    assert normalize(["NVIDIA", "  ", "", "AMD"]) == ["NVIDIA", "AMD"]


def test_order_and_first_occurrence_preserved():
    result = normalize(["Broadcom", "Intel", "Broadcom Inc.", "AMD"])
    assert result == ["Broadcom", "Intel", "AMD"]
