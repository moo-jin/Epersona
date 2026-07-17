from datetime import datetime, timedelta, timezone

from app.utils import file_utils
from app.core.schemas import MacroContext


def test_cache_inspector_lists_details_and_deletes(tmp_path, monkeypatch) -> None:
    macro_dir = tmp_path / "macro_contexts"
    behavior_dir = tmp_path / "behavior_frameworks"
    company_dir = tmp_path / "company_profiles"
    event_dir = tmp_path / "event_contexts"
    evidence_dir = tmp_path / "event_evidence"
    judgment_dir = tmp_path / "event_judgments"
    prompt_dir = tmp_path / "prompt_bundles"
    simulation_dir = tmp_path / "simulations"
    comparison_dir = tmp_path / "comparisons"
    interaction_dir = tmp_path / "interaction_graphs"
    base_value_chain_dir = tmp_path / "base_value_chains"
    event_graph_overlay_dir = tmp_path / "event_graph_overlays"
    round_dir = tmp_path / "round_simulations"
    scenario_dir = tmp_path / "scenario_branches"
    output_dir = tmp_path / "outputs"

    monkeypatch.setattr(file_utils, "MACRO_CONTEXT_CACHE_DIR", macro_dir)
    monkeypatch.setattr(file_utils, "BEHAVIOR_FRAMEWORK_CACHE_DIR", behavior_dir)
    monkeypatch.setattr(file_utils, "COMPANY_PROFILE_CACHE_DIR", company_dir)
    monkeypatch.setattr(file_utils, "EVENT_CONTEXT_CACHE_DIR", event_dir)
    monkeypatch.setattr(file_utils, "EVENT_EVIDENCE_CACHE_DIR", evidence_dir)
    monkeypatch.setattr(file_utils, "EVENT_JUDGMENT_CACHE_DIR", judgment_dir)
    monkeypatch.setattr(file_utils, "PROMPT_CACHE_DIR", prompt_dir)
    monkeypatch.setattr(file_utils, "SIMULATION_CACHE_DIR", simulation_dir)
    monkeypatch.setattr(file_utils, "COMPARISON_CACHE_DIR", comparison_dir)
    monkeypatch.setattr(file_utils, "INTERACTION_GRAPH_CACHE_DIR", interaction_dir)
    monkeypatch.setattr(file_utils, "BASE_VALUE_CHAIN_CACHE_DIR", base_value_chain_dir)
    monkeypatch.setattr(file_utils, "EVENT_GRAPH_OVERLAY_CACHE_DIR", event_graph_overlay_dir)
    monkeypatch.setattr(file_utils, "ROUND_SIMULATION_CACHE_DIR", round_dir)
    monkeypatch.setattr(file_utils, "SCENARIO_BRANCH_CACHE_DIR", scenario_dir)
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
    assert entries[0]["reusable"] is True
    assert entries[0]["cache_state"] == "active"
    assert entries[0]["remaining_seconds"] > 0

    detail = file_utils.cache_entry_detail("macro_context", "abc.json")

    assert detail["data"]["payload"]["scope"] == "global corporate and technology markets"

    file_utils.delete_cache_entry("macro_context", "abc.json")

    assert not path.exists()


def test_cache_inspector_marks_expired_entries_as_archived(tmp_path, monkeypatch) -> None:
    macro_dir = tmp_path / "macro_contexts"
    monkeypatch.setattr(file_utils, "MACRO_CONTEXT_CACHE_DIR", macro_dir)

    path = macro_dir / "expired.json"
    file_utils.write_json(
        path,
        {
            "created_at": (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat(),
            "payload": {
                "scope": "global corporate markets",
                "summary": "An expired snapshot.",
            },
        },
    )

    entry = next(item for item in file_utils.list_cache_entries() if item["filename"] == path.name)

    assert entry["expired"] is True
    assert entry["reusable"] is False
    assert entry["cache_state"] == "archived"
    assert entry["remaining_seconds"] == 0


def test_read_cache_ignores_invalid_json_and_atomic_write_leaves_no_temp_file(tmp_path) -> None:
    path = tmp_path / "macro.json"
    path.write_text('{"created_at":', encoding="utf-8")

    assert file_utils.read_cache(path, MacroContext, 24) is None

    file_utils.write_cache(
        path,
        {
            "scope": "global markets",
            "summary": "Stable cache replacement",
            "key_indicators": [],
            "market_trends": [],
            "risks": [],
            "unknowns": [],
        },
    )

    assert file_utils.read_cache(path, MacroContext, 24) is not None
    assert list(tmp_path.glob("*.tmp")) == []
