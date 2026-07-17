from app.utils import file_utils


def test_cache_inspector_lists_details_and_deletes(tmp_path, monkeypatch) -> None:
    macro_dir = tmp_path / "macro_contexts"
    behavior_dir = tmp_path / "behavior_frameworks"
    company_dir = tmp_path / "company_profiles"
    event_dir = tmp_path / "event_contexts"
    prompt_dir = tmp_path / "prompt_bundles"
    simulation_dir = tmp_path / "simulations"
    comparison_dir = tmp_path / "comparisons"
    interaction_dir = tmp_path / "interaction_graphs"
    round_dir = tmp_path / "round_simulations"
    scenario_dir = tmp_path / "scenario_branches"
    output_dir = tmp_path / "outputs"

    monkeypatch.setattr(file_utils, "MACRO_CONTEXT_CACHE_DIR", macro_dir)
    monkeypatch.setattr(file_utils, "BEHAVIOR_FRAMEWORK_CACHE_DIR", behavior_dir)
    monkeypatch.setattr(file_utils, "COMPANY_PROFILE_CACHE_DIR", company_dir)
    monkeypatch.setattr(file_utils, "EVENT_CONTEXT_CACHE_DIR", event_dir)
    monkeypatch.setattr(file_utils, "PROMPT_CACHE_DIR", prompt_dir)
    monkeypatch.setattr(file_utils, "SIMULATION_CACHE_DIR", simulation_dir)
    monkeypatch.setattr(file_utils, "COMPARISON_CACHE_DIR", comparison_dir)
    monkeypatch.setattr(file_utils, "INTERACTION_GRAPH_CACHE_DIR", interaction_dir)
    monkeypatch.setattr(file_utils, "ROUND_SIMULATION_CACHE_DIR", round_dir)
    monkeypatch.setattr(file_utils, "SCENARIO_BRANCH_CACHE_DIR", scenario_dir)
    monkeypatch.setattr(file_utils, "CLASSIFICATION_CACHE_DIR", tmp_path / "classifications")
    monkeypatch.setattr(file_utils, "CONSENSUS_CACHE_DIR", tmp_path / "consensus_simulations")
    monkeypatch.setattr(file_utils, "OUTPUT_DIR", output_dir)

    path = macro_dir / "abc.json"
    file_utils.write_cache(
        path,
        {
            "scope": "global corporate and technology markets",
            "summary": "Rates and AI capex are the main macro signals.",
            "key_indicators": [],
            "market_trends": [],
            "risks": [],
            "unknowns": [],
        },
    )

    entries = file_utils.list_cache_entries()

    assert len(entries) == 1
    assert entries[0]["cache_type"] == "macro_context"
    assert entries[0]["filename"] == "abc.json"
    assert entries[0]["expired"] is False

    detail = file_utils.cache_entry_detail("macro_context", "abc.json")

    assert detail["data"]["payload"]["scope"] == "global corporate and technology markets"

    file_utils.delete_cache_entry("macro_context", "abc.json")

    assert not path.exists()
