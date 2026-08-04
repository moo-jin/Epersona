from app.core.schemas import CompanyProfile
from app.core.wiki_entities import EntityStore, _parse_page, normalize_alias


def make_store(tmp_path) -> EntityStore:
    return EntityStore(tmp_path / "knowledge")


def sample_profile(**overrides) -> CompanyProfile:
    payload = {
        "company_name": "NVIDIA",
        "business_model": "AI accelerator design and platform sales.",
        "major_products": ["H100", "B200"],
        "major_customers": ["Microsoft", "Meta"],
        "management_stance": "aggressive counter-cyclical investor",
        "crisis_track_record": ["2022 crypto crash: cut supply, protected pricing"],
    }
    payload.update(overrides)
    return CompanyProfile(**payload)


# ----------------------------------------------------------------- events


def test_new_event_page_roundtrip(tmp_path):
    store = make_store(tmp_path)
    res = store.resolve_event("HBM shortage deepens across 2026.")
    assert res.is_new and res.via == "new"
    page = _parse_page(store.events_dir / f"{res.event_id}.md")
    assert page.meta["canonical"] == "HBM shortage deepens across 2026."
    assert page.meta["aliases"] == ["HBM shortage deepens across 2026."]


def test_exact_resolution_is_zero_call_and_normalized(tmp_path):
    store = make_store(tmp_path)
    first = store.resolve_event("Power crunch hits AI datacenters.")

    calls = []

    def matcher(new_event, candidates):
        calls.append(new_event)
        return -1

    again = store.resolve_event("  power CRUNCH hits ai datacenters. ", matcher=matcher)
    assert again.event_id == first.event_id
    assert again.canonical == first.canonical
    assert calls == []


def test_similarity_match_records_alias_permanently(tmp_path):
    store = make_store(tmp_path)
    original = store.resolve_event("HBM supply shortage worsens.")

    matcher_calls = []

    def matcher(new_event, candidates):
        matcher_calls.append(new_event)
        return 0

    res = store.resolve_event("HBM super supply", matcher=matcher)
    assert res.via == "similarity"
    assert res.event_id == original.event_id
    assert res.canonical == "HBM supply shortage worsens."
    assert len(matcher_calls) == 1

    # The verdict is permanent: the same phrasing now resolves exactly.
    def failing_matcher(new_event, candidates):
        raise AssertionError("must not be called after alias is recorded")

    repeat = store.resolve_event("HBM super supply", matcher=failing_matcher)
    assert repeat.event_id == original.event_id
    assert repeat.via == "exact"


def test_no_match_creates_second_page(tmp_path):
    store = make_store(tmp_path)
    store.resolve_event("HBM supply shortage worsens.")
    res = store.resolve_event("Major bank liquidity stress.", matcher=lambda e, c: -1)
    assert res.is_new
    assert len(list(store.events_dir.glob("*.md"))) == 2


def test_korean_event_gets_hash_fallback_id(tmp_path):
    store = make_store(tmp_path)
    res = store.resolve_event("HBM 공급 부족 심화")
    assert res.event_id  # non-empty ascii-safe filename
    assert (store.events_dir / f"{res.event_id}.md").exists()


# -------------------------------------------------------------- companies


def test_company_alias_resolution(tmp_path):
    store = make_store(tmp_path)
    first = store.resolve_company("SK hynix")
    assert first.is_new
    store.add_company_alias(first.company_id, "SK하이닉스")
    variant = store.resolve_company("sk하이닉스")
    assert variant.company_id == first.company_id
    assert variant.canonical == "SK hynix"


def test_profile_ingest_replaces_snapshot_and_appends_log(tmp_path):
    store = make_store(tmp_path)
    company = store.resolve_company("NVIDIA")

    store.ingest_company_profile(company.company_id, sample_profile())
    knowledge_v1 = store.company_knowledge(company.company_id)
    assert "H100" in knowledge_v1
    assert "위기 대응 이력" in knowledge_v1

    store.ingest_company_profile(
        company.company_id, sample_profile(major_products=["B200", "GB300"])
    )
    knowledge_v2 = store.company_knowledge(company.company_id)
    # Snapshot replaced, not duplicated.
    assert knowledge_v2.count("## 프로필") == 1
    assert "GB300" in knowledge_v2
    # Observation log accumulates one line per ingest.
    assert knowledge_v2.count("프로필 재조사 반영") == 2


def test_company_knowledge_is_capped(tmp_path):
    store = make_store(tmp_path)
    company = store.resolve_company("NVIDIA")
    store.ingest_company_profile(
        company.company_id,
        sample_profile(major_products=[f"product-{i}" for i in range(200)]),
    )
    capped = store.company_knowledge(company.company_id, cap_chars=500)
    assert len(capped) <= 500


def test_unknown_company_knowledge_is_empty(tmp_path):
    store = make_store(tmp_path)
    assert store.company_knowledge("nonexistent") == ""


def test_normalize_alias():
    assert normalize_alias("  HBM  Super   Supply ") == "hbm super supply"


# -------------------------------------------------------------- relations


def test_add_relation_dedupes_and_mirrors_to_body(tmp_path):
    store = make_store(tmp_path)
    nvidia = store.resolve_company("NVIDIA")
    hynix = store.resolve_company("SK hynix")

    assert store.add_relation("company", nvidia.company_id, hynix.company_id, "depends_on", "HBM supply")
    # Same (target, type) again: no-op.
    assert not store.add_relation("company", nvidia.company_id, hynix.company_id, "depends_on")
    # Different type on the same pair: recorded.
    assert store.add_relation("company", nvidia.company_id, hynix.company_id, "competes_with")

    entity = store.get_entity("company", nvidia.company_id)
    assert len(entity["meta"]["relations"]) == 2
    assert f"[[{hynix.company_id}]]" in entity["body"]
    assert entity["body"].count("## 관계") == 1


def test_record_event_run_links_participants_both_ways(tmp_path):
    store = make_store(tmp_path)
    event = store.resolve_event("HBM shortage deepens.")
    nvidia = store.resolve_company("NVIDIA")
    hynix = store.resolve_company("SK hynix")

    store.record_event_run(event.event_id, [nvidia.company_id, hynix.company_id], mode="fast")

    event_page = store.get_entity("event", event.event_id)
    assert event_page["meta"]["companies"] == [nvidia.company_id, hynix.company_id]
    assert f"[[{nvidia.company_id}]]" in event_page["body"]
    assert "실행 기록" in event_page["body"]

    company_page = store.get_entity("company", nvidia.company_id)
    relations = company_page["meta"]["relations"]
    assert any(r["to"] == event.event_id and r["type"] == "simulated_in" for r in relations)

    # Re-running the same event keeps the participant list deduplicated.
    store.record_event_run(event.event_id, [nvidia.company_id], mode="fast")
    event_page = store.get_entity("event", event.event_id)
    assert event_page["meta"]["companies"] == [nvidia.company_id, hynix.company_id]
    assert event_page["body"].count("## 참여 기업") == 1


def test_record_graph_relations_maps_company_edges_only(tmp_path):
    from tests.test_formatter import sample_interaction_graph

    store = make_store(tmp_path)
    nvidia = store.resolve_company("NVIDIA")
    hynix = store.resolve_company("SK hynix")

    recorded = store.record_graph_relations([nvidia.company_id, hynix.company_id], sample_interaction_graph())
    assert recorded == 1

    entity = store.get_entity("company", nvidia.company_id)
    assert entity["meta"]["relations"] == [
        {"to": hynix.company_id, "type": "depends_on", "note": "NVIDIA depends on HBM supply."}
    ]

    # Second recording of the same graph: fully deduplicated.
    assert store.record_graph_relations([nvidia.company_id, hynix.company_id], sample_interaction_graph()) == 0


def test_page_path_rejects_traversal(tmp_path):
    store = make_store(tmp_path)
    assert store.get_entity("company", "../../etc/passwd") is None
    assert store.get_entity("company", "..") is None
