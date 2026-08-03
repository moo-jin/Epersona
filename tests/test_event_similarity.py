from app.core.controller import AppController
from app.core.schemas import EventMatch
from app.core.wiki_entities import EntityStore
from tests.test_prompt_builder import FakePromptBuilder, FakeSimulator, patch_cache_dirs


class FakeMatchClient:
    def __init__(self, match_index: int = -1):
        self.match_index = match_index
        self.match_calls = 0
        self.web_search_tool = None

    def match_equivalent_event(self, new_event, candidate_events, **kwargs):
        self.match_calls += 1
        return EventMatch(match_index=self.match_index, reason="test")


def make_controller(client) -> AppController:
    controller = AppController(prompt_builder=FakePromptBuilder(), simulator=FakeSimulator())
    controller.openai_client = client
    return controller


def event_pages(controller) -> list:
    store: EntityStore = controller.wiki_store
    if not store.events_dir.exists():
        return []
    return sorted(store.events_dir.glob("*.md"))


def test_new_event_creates_wiki_page_without_llm_call(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient()
    controller = make_controller(client)

    event = "HBM supply shortage worsens while AI GPU demand stays strong."
    assert controller.resolve_canonical_event(event) == event
    # No previous events: no candidates, so no similarity call.
    assert client.match_calls == 0
    pages = event_pages(controller)
    assert len(pages) == 1


def test_normalized_exact_match_skips_llm(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=-1)
    controller = make_controller(client)

    original = "HBM supply shortage worsens while AI GPU demand stays strong."
    controller.resolve_canonical_event(original)
    # Same event with different casing/whitespace maps back without an API call.
    variant = "  hbm SUPPLY shortage   worsens while ai gpu demand stays strong.  "
    assert controller.resolve_canonical_event(variant) == original
    assert client.match_calls == 0


def test_paraphrase_maps_to_canonical_event_via_llm(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=0)
    controller = make_controller(client)

    original = "HBM supply shortage worsens while AI GPU demand stays strong."
    controller.resolve_canonical_event(original)
    paraphrase = "HBM 공급 부족이 심화되는 가운데 AI GPU 수요는 여전히 강하다."
    assert controller.resolve_canonical_event(paraphrase) == original
    assert client.match_calls == 1
    # The paraphrase must NOT create a separate event page.
    assert len(event_pages(controller)) == 1


def test_similarity_verdict_is_recorded_as_alias(tmp_path, monkeypatch):
    """Regression for the 2026-08-04 cache split: after one similarity verdict,
    re-resolving the same phrasing must be an exact zero-call lookup, so every
    call site in a run (discovery, multi pipeline) lands on the same canonical."""
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=0)
    controller = make_controller(client)

    original = "HBM supply shortage worsens while AI GPU demand stays strong."
    controller.resolve_canonical_event(original)
    paraphrase = "HBM super supply"
    assert controller.resolve_canonical_event(paraphrase) == original
    assert client.match_calls == 1

    # Second resolution of the same phrasing: alias hit, no further LLM calls.
    assert controller.resolve_canonical_event(paraphrase) == original
    assert client.match_calls == 1

    # A fresh controller (new run) sees the recorded alias too.
    second_client = FakeMatchClient(match_index=-1)
    second_controller = make_controller(second_client)
    assert second_controller.resolve_canonical_event(paraphrase) == original
    assert second_client.match_calls == 0


def test_non_matching_event_registers_separately(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=-1)
    controller = make_controller(client)

    first = "HBM supply shortage worsens while AI GPU demand stays strong."
    second = "US bank liquidity stress triggers deposit flight to large banks."
    controller.resolve_canonical_event(first)
    assert controller.resolve_canonical_event(second) == second
    assert client.match_calls == 1
    assert len(event_pages(controller)) == 2


def test_similarity_can_be_disabled(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=0)
    controller = make_controller(client)
    controller.event_similarity_enabled = False

    event = "Some event."
    assert controller.resolve_canonical_event(event) == event
    assert client.match_calls == 0
    assert event_pages(controller) == []
