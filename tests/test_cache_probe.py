from datetime import datetime, timedelta, timezone

from app.core import cache_probe
from app.utils import file_utils, history


def _patch_dirs(tmp_path, monkeypatch):
    for module in (file_utils, cache_probe):
        monkeypatch.setattr(module, "MACRO_CONTEXT_CACHE_DIR", tmp_path / "macro_contexts", raising=False)
        monkeypatch.setattr(module, "BEHAVIOR_FRAMEWORK_CACHE_DIR", tmp_path / "behavior_frameworks", raising=False)
        monkeypatch.setattr(module, "COMPANY_PROFILE_CACHE_DIR", tmp_path / "company_profiles", raising=False)
        monkeypatch.setattr(module, "EVENT_CONTEXT_CACHE_DIR", tmp_path / "event_contexts", raising=False)
        monkeypatch.setattr(module, "CLASSIFICATION_CACHE_DIR", tmp_path / "classifications", raising=False)
    monkeypatch.setattr(file_utils, "EVENT_REGISTRY_PATH", tmp_path / "event_registry.json", raising=False)
    monkeypatch.setattr(history, "HISTORY_PATH", tmp_path / "run_history.jsonl", raising=False)
    import app.core.wiki_entities as wiki_entities

    monkeypatch.setattr(wiki_entities, "KNOWLEDGE_ROOT", tmp_path / "knowledge", raising=False)


def test_cold_estimate_counts_everything_live(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)
    plan = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], "HBM supply shortage worsens.")
    assert plan["total_calls"] > 20
    assert plan["live_calls"] == plan["total_calls"]
    assert plan["cached_calls"] == 0
    assert plan["chained_predicted_from_history"] is False


def test_exact_layer_hits_reduce_live_calls(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)
    event = "HBM supply shortage worsens."
    file_utils.write_cache(
        cache_probe.MACRO_CONTEXT_CACHE_DIR / f"{file_utils.cache_key('global_corporate_markets', 'default')}.json",
        {"scope": "global", "summary": "s"},
    )
    file_utils.write_cache(
        cache_probe.COMPANY_PROFILE_CACHE_DIR / f"{file_utils.cache_key('NVIDIA', 'default')}.json",
        {"company_name": "NVIDIA", "business_model": "b"},
    )
    plan = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], event)
    other = cache_probe.estimate_cache_plan(["Google", "Apple"], "totally different event")
    assert plan["live_calls"] < plan["total_calls"]
    # macro 1 + one of two profiles = definitive savings of 2
    assert plan["cached_calls"] == 2
    # macro context is event-independent, so it still hits for a different request
    assert other["cached_calls"] == 1
    macro_stage = next(item for item in other["stages"] if item["stage"] == "macro context")
    assert macro_stage["cached"] is True


def test_recent_identical_run_predicts_chained_stages_cached(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)
    event = "HBM supply shortage worsens."
    history.append_run_history(
        {
            "result_type": "multi_company_comparison",
            "companies": ["NVIDIA", "SK hynix", "AMD"],
            "event": event,
        }
    )
    plan = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], event)
    assert plan["chained_predicted_from_history"] is True
    rounds_stage = next(item for item in plan["stages"] if item["stage"] == "rounds")
    assert rounds_stage["cached"] is True
    assert plan["live_calls"] < plan["total_calls"]


def test_old_run_does_not_predict_cache(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)
    event = "HBM supply shortage worsens."
    stale = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
    (tmp_path / "run_history.jsonl").write_text(
        '{"created_at": "%s", "result_type": "multi_company_comparison", "companies": ["NVIDIA", "SK hynix"], "event": "%s"}\n'
        % (stale, event),
        encoding="utf-8",
    )
    plan = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], event)
    assert plan["chained_predicted_from_history"] is False


def test_classification_cache_read_remaps_mangled_company_keys(tmp_path):
    from app.core.controller import AppController
    from app.core.schemas import ClusterClassificationResponse, CompanyClassification
    from app.utils import file_utils

    response = ClusterClassificationResponse(
        classifications={
            "NVIDIA": CompanyClassification(sector="semiconductors_semi_equipment", stage="core"),
            "SK hynix": CompanyClassification(sector="semiconductors_semi_equipment", stage="core"),
        }
    )
    path = tmp_path / "cls.json"
    file_utils.write_cache(path, response)
    reread = file_utils.read_cache(path, ClusterClassificationResponse, 24)

    # read_cache mangles the company-name keys...
    assert "NVIDIA" not in reread.classifications
    # ...and the remap restores them for the requested companies.
    remapped = AppController._remap_classification_keys(["NVIDIA", "SK hynix"], reread.classifications)
    assert set(remapped.keys()) == {"NVIDIA", "SK hynix"}
    assert remapped["SK hynix"].sector == "semiconductors_semi_equipment"


def test_estimate_honors_depth_overrides(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)
    event = "HBM supply shortage worsens."
    deep = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], event, competitor_max=4, ecosystem_max=3, round_count=5)
    fast = cache_probe.estimate_cache_plan(["NVIDIA", "SK hynix"], event, competitor_max=1, ecosystem_max=0, round_count=2)
    assert fast["total_calls"] < deep["total_calls"] / 2
    stages = {stage["stage"]: stage for stage in fast["stages"]}
    assert "ecosystem mapping" not in stages  # clusters disabled entirely
