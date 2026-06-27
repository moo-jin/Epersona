from app.utils import history


def test_run_history_append_list_and_clear(tmp_path, monkeypatch) -> None:
    path = tmp_path / "run_history.jsonl"
    monkeypatch.setattr(history, "HISTORY_PATH", path)
    monkeypatch.setattr(history, "OUTPUT_DIR", tmp_path)

    history.append_run_history(
        {
            "result_type": "single_company",
            "companies": ["NVIDIA"],
            "event": "HBM shortage",
            "summary": "Test summary",
            "quality_score": 0.7,
            "cache_hit": False,
        }
    )

    entries = history.list_run_history()

    assert len(entries) == 1
    assert entries[0]["companies"] == ["NVIDIA"]
    assert entries[0]["event"] == "HBM shortage"

    history.clear_run_history()

    assert history.list_run_history() == []
