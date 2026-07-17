from app.core.controller import AppController
from app.core.schemas import EventMatch
from app.utils import file_utils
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


def test_new_event_is_registered_without_llm_call(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient()
    controller = make_controller(client)

    event = "HBM supply shortage worsens while AI GPU demand stays strong."
    assert controller.resolve_canonical_event(event) == event
    # Registry was empty: no candidates, so no similarity call.
    assert client.match_calls == 0
    assert file_utils.load_event_registry()[0]["event"] == event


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
    # The paraphrase must NOT be registered as a separate event.
    assert len(file_utils.load_event_registry()) == 1


def test_non_matching_event_registers_separately(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=-1)
    controller = make_controller(client)

    first = "HBM supply shortage worsens while AI GPU demand stays strong."
    second = "US bank liquidity stress triggers deposit flight to large banks."
    controller.resolve_canonical_event(first)
    assert controller.resolve_canonical_event(second) == second
    assert client.match_calls == 1
    assert len(file_utils.load_event_registry()) == 2


def test_similarity_can_be_disabled(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeMatchClient(match_index=0)
    controller = make_controller(client)
    controller.event_similarity_enabled = False

    event = "Some event."
    assert controller.resolve_canonical_event(event) == event
    assert client.match_calls == 0
    assert file_utils.load_event_registry() == []
