from app.core.cache_reuse import (
    build_scenario_signature,
    cache_request_metadata,
    compare_scenario_signatures,
    evaluate_cache_reuse_shadow,
    normalize_event_text,
)
from app.core.schemas import EventEvidence, EventEvidenceBatch
from app.utils import file_utils


def patch_cache_dirs(tmp_path, monkeypatch) -> None:
    names = {
        "MACRO_CONTEXT_CACHE_DIR": "macro_contexts",
        "BEHAVIOR_FRAMEWORK_CACHE_DIR": "behavior_frameworks",
        "COMPANY_PROFILE_CACHE_DIR": "company_profiles",
        "EVENT_CONTEXT_CACHE_DIR": "event_contexts",
        "EVENT_EVIDENCE_CACHE_DIR": "event_evidence",
        "EVENT_JUDGMENT_CACHE_DIR": "event_judgments",
        "PROMPT_CACHE_DIR": "prompt_bundles",
        "SIMULATION_CACHE_DIR": "simulations",
        "COMPARISON_CACHE_DIR": "comparisons",
        "INTERACTION_GRAPH_CACHE_DIR": "interaction_graphs",
        "BASE_VALUE_CHAIN_CACHE_DIR": "base_value_chains",
        "EVENT_GRAPH_OVERLAY_CACHE_DIR": "event_graph_overlays",
        "ROUND_SIMULATION_CACHE_DIR": "round_simulations",
        "SCENARIO_BRANCH_CACHE_DIR": "scenario_branches",
        "OUTPUT_DIR": "outputs",
    }
    for attribute, directory in names.items():
        monkeypatch.setattr(file_utils, attribute, tmp_path / directory)


def test_event_evidence_batch_finds_companies_case_insensitively() -> None:
    batch = EventEvidenceBatch(
        items=[
            EventEvidence(company_name="NVIDIA", event_summary="GPU demand exposure."),
            EventEvidence(company_name="SK hynix", event_summary="HBM supply exposure."),
        ]
    )
    assert batch.find("nvidia") is not None
    assert batch.find(" SK HYNIX ") is not None
    assert batch.find("TSMC") is None


def test_event_evidence_batch_rejects_empty_items() -> None:
    import pytest

    with pytest.raises(ValueError):
        EventEvidenceBatch(items=[])


def test_punctuation_and_case_only_differences_normalize_identically() -> None:
    base = normalize_event_text("HBM 공급 부족이 심화되고 있다")
    assert normalize_event_text("HBM 공급 부족이 심화되고 있다.") == base
    assert normalize_event_text("hbm 공급 부족이  심화되고 있다!") == base
    assert normalize_event_text("HBM 공급 부족이 심화되고 있다 ") == base


def test_decimal_numbers_survive_normalization() -> None:
    normalized = normalize_event_text("GPT-5.5 출시로 3.2nm 수요가 급증한다.")
    assert "5.5" in normalized
    assert "3.2nm" in normalized
    assert not normalized.endswith(".")


def test_punctuation_only_difference_yields_identical_signature() -> None:
    left = build_scenario_signature("HBM supply shortage worsens.", ["NVIDIA"])
    right = build_scenario_signature("HBM supply shortage worsens", ["NVIDIA"])
    assert left.normalized_event == right.normalized_event
    score, conflicts = compare_scenario_signatures(left, right)
    assert score == 1.0
    assert conflicts == []


def test_similar_paraphrases_are_equivalent_but_opposite_direction_is_not() -> None:
    base = build_scenario_signature(
        "HBM supply shortage worsens while AI GPU demand from cloud providers remains strong.",
        ["NVIDIA"],
    )
    paraphrase = build_scenario_signature(
        "AI GPU demand stays strong as HBM supply constraints intensify.",
        ["NVIDIA"],
    )
    opposite = build_scenario_signature(
        "HBM supply constraints ease while AI GPU demand remains strong.",
        ["NVIDIA"],
    )

    equivalent_score, equivalent_conflicts = compare_scenario_signatures(base, paraphrase)
    opposite_score, opposite_conflicts = compare_scenario_signatures(base, opposite)

    assert equivalent_score >= 0.84
    assert equivalent_conflicts == []
    assert opposite_score < 0.84
    assert "event direction changed" in opposite_conflicts


def test_shadow_policy_reports_hard_and_warm_reuse_without_changing_cache(tmp_path, monkeypatch) -> None:
    patch_cache_dirs(tmp_path, monkeypatch)
    event = "HBM supply shortage worsens while AI GPU demand remains strong."
    signature = build_scenario_signature(event, ["NVIDIA"])
    metadata = cache_request_metadata(signature)

    file_utils.write_cache(
        file_utils.COMPANY_PROFILE_CACHE_DIR / "company.json",
        {
            "company_name": "NVIDIA",
            "business_model": "AI computing platform company",
        },
        metadata=metadata,
    )
    file_utils.write_cache(
        file_utils.EVENT_CONTEXT_CACHE_DIR / "event.json",
        {
            "company_name": "NVIDIA",
            "event_summary": event,
        },
        metadata=metadata,
    )
    file_utils.write_cache(
        file_utils.EVENT_JUDGMENT_CACHE_DIR / "judgment.json",
        {
            "company_name": "NVIDIA",
            "pressure_points": ["Supply pressure"],
            "likely_constraints": ["Capacity"],
            "unknowns": ["Duration"],
        },
        metadata=metadata,
    )

    equivalent_report = evaluate_cache_reuse_shadow(
        "AI GPU demand stays strong as HBM supply constraints intensify.",
        ["NVIDIA"],
    )
    exact_report = evaluate_cache_reuse_shadow(event, ["NVIDIA"])
    changed_report = evaluate_cache_reuse_shadow(
        "HBM supply constraints ease while AI GPU demand remains strong.",
        ["NVIDIA"],
    )

    company_decision = next(
        item for item in equivalent_report.decisions if item.cache_type == "company_profile"
    )
    equivalent_event = next(
        item for item in equivalent_report.decisions if item.cache_type == "event_evidence"
    )
    changed_event = next(
        item for item in changed_report.decisions if item.cache_type == "event_evidence"
    )
    judgment_decision = next(
        item for item in equivalent_report.decisions if item.cache_type == "event_judgment"
    )
    exact_judgment_decision = next(
        item for item in exact_report.decisions if item.cache_type == "event_judgment"
    )

    assert company_decision.decision == "hard"
    assert equivalent_event.decision == "hard"
    assert changed_event.decision == "warm"
    assert judgment_decision.decision == "warm"
    assert judgment_decision.application == "recompute"
    assert exact_judgment_decision.decision == "hard"
    assert exact_judgment_decision.application == "exact_only"
    assert all(item.cache_type != "interaction_graph" for item in equivalent_report.decisions)
    assert (file_utils.EVENT_CONTEXT_CACHE_DIR / "event.json").exists()
