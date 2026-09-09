from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app import web_server
from app.utils import file_utils, history


def configure_runtime_paths(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(file_utils, "MACRO_CONTEXT_CACHE_DIR", tmp_path / "cache" / "macro_contexts")
    monkeypatch.setattr(file_utils, "BEHAVIOR_FRAMEWORK_CACHE_DIR", tmp_path / "cache" / "behavior_frameworks")
    monkeypatch.setattr(file_utils, "COMPANY_PROFILE_CACHE_DIR", tmp_path / "cache" / "company_profiles")
    monkeypatch.setattr(file_utils, "EVENT_CONTEXT_CACHE_DIR", tmp_path / "cache" / "event_contexts")
    monkeypatch.setattr(file_utils, "PROMPT_CACHE_DIR", tmp_path / "cache" / "prompt_bundles")
    monkeypatch.setattr(file_utils, "SIMULATION_CACHE_DIR", tmp_path / "cache" / "simulations")
    monkeypatch.setattr(file_utils, "COMPARISON_CACHE_DIR", tmp_path / "cache" / "comparisons")
    monkeypatch.setattr(file_utils, "INTERACTION_GRAPH_CACHE_DIR", tmp_path / "cache" / "interaction_graphs")
    monkeypatch.setattr(file_utils, "ROUND_SIMULATION_CACHE_DIR", tmp_path / "cache" / "round_simulations")
    monkeypatch.setattr(file_utils, "SCENARIO_BRANCH_CACHE_DIR", tmp_path / "cache" / "scenario_branches")
    monkeypatch.setattr(file_utils, "CLASSIFICATION_CACHE_DIR", tmp_path / "cache" / "classifications")
    monkeypatch.setattr(file_utils, "CONSENSUS_CACHE_DIR", tmp_path / "cache" / "consensus_simulations")
    monkeypatch.setattr(file_utils, "EVENT_REGISTRY_PATH", tmp_path / "cache" / "event_registry.json")
    monkeypatch.setattr(history, "HISTORY_PATH", tmp_path / "outputs" / "run_history.jsonl")
    monkeypatch.setattr(web_server, "OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(web_server, "LAST_RESULT_PATH", tmp_path / "outputs" / "last_result.json")
    monkeypatch.setenv("EPERSONA_DATA_ROOT", str(tmp_path))


def backup_payload() -> dict:
    created_at = datetime.now(timezone.utc).isoformat()
    event = "HBM 공급 부족이 심화되는 가운데, 클라우드 업체들의 AI GPU 수요는 여전히 강하다."
    return {
        "cache_entries": [
            {
                "cache_type": "macro_context",
                "filename": "abc.json",
                "data": {
                    "created_at": created_at,
                    "payload": {
                        "scope": "global corporate and technology markets",
                        "summary": "AI infrastructure demand remains strong.",
                    },
                },
            }
        ],
        "history_entries": [
            {
                "created_at": created_at,
                "result_type": "multi_company_comparison",
                "event": event,
                "cache_hit": False,
            }
        ],
        "last_result": {"saved_at": created_at, "payload": {"event": event}},
    }


def test_runtime_backup_restore_is_retry_safe(tmp_path, monkeypatch) -> None:
    configure_runtime_paths(tmp_path, monkeypatch)
    payload = backup_payload()

    first = web_server.restore_runtime_backup(payload)
    second = web_server.restore_runtime_backup(payload)

    assert first == {
        "cache_created": 1,
        "cache_total": 1,
        "history_created": 1,
        "history_total": 1,
        "last_result_created": 1,
    }
    assert second == {
        "cache_created": 0,
        "cache_total": 1,
        "history_created": 0,
        "history_total": 1,
        "last_result_created": 0,
    }
    assert web_server.load_last_result() == payload["last_result"]
    assert file_utils.load_event_registry()[0]["event"] == payload["history_entries"][0]["event"]


def test_runtime_backup_restore_refuses_ephemeral_root(monkeypatch) -> None:
    monkeypatch.delenv("EPERSONA_DATA_ROOT", raising=False)

    with pytest.raises(RuntimeError, match="Persistent data root"):
        web_server.restore_runtime_backup(backup_payload())


def test_restore_cache_entry_refuses_different_existing_data(tmp_path, monkeypatch) -> None:
    configure_runtime_paths(tmp_path, monkeypatch)
    item = backup_payload()["cache_entries"][0]
    assert file_utils.restore_cache_entry(item["cache_type"], item["filename"], item["data"])

    changed = {**item["data"], "payload": {"summary": "different"}}
    with pytest.raises(FileExistsError, match="Refusing to replace"):
        file_utils.restore_cache_entry(item["cache_type"], item["filename"], changed)
