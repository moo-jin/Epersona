import threading

from app.core.comparator import ComparisonSynthesizer
from app.core.schemas import (
    ActorOutlook,
    AgentRoundMove,
    DirectedPublicMessage,
    RoundEffect,
    RoundFinalSynthesis,
    RoundMarketAssessment,
)
from tests.test_formatter import sample_comparison, sample_interaction_graph


class FakeRoundClient:
    def __init__(self):
        self.move_calls = 0
        self.referee_calls = 0
        self.web_search_tool = None

    def generate_round_shock_assessment(self, **kwargs):
        return RoundMarketAssessment(
            title="Initial shock",
            market_effects=[RoundEffect(description="shock", affected_parties=["NVIDIA"], confidence=0.5)],
            updated_bottlenecks=["hbm"],
        )

    def generate_agent_round_move(self, actor, round_number, **kwargs):
        self.move_calls += 1
        return AgentRoundMove(
            actor=actor,
            action=f"round {round_number} action",
            rationale="private",
            public_signal="signal",
            affects=["nvidia"],
            internal_moves=["shift capex"],
            public_messages=[],
            confidence=0.5,
        )

    def generate_round_market_assessment(self, round_number, **kwargs):
        self.referee_calls += 1
        return RoundMarketAssessment(
            title=f"Round {round_number} assessment",
            market_effects=[RoundEffect(description="effect", affected_parties=["NVIDIA"], confidence=0.5)],
            updated_bottlenecks=[],
        )

    def generate_round_final_synthesis(self, **kwargs):
        return RoundFinalSynthesis(
            headline="Done.",
            final_market_state="stable",
            actor_outlooks=[ActorOutlook(actor="NVIDIA", direction="up", conviction="medium", rationale="r")],
            winners=["NVIDIA"],
            losers_or_pressured_parties=["x"],
            watch_items=["w"],
            unknowns=["u"],
            confidence=0.6,
        )


def _payload(company):
    return {
        "company": company,
        "context_bundle": {"company_name": company, "company_profile": {"business_model": "b"}},
        "simulation": {"company": company, "core_assumption": "a", "pressure_points": []},
    }


def test_multi_agent_rounds_honor_round_count_override(monkeypatch):
    monkeypatch.setenv("ROUND_SIM_MULTI_AGENT", "1")
    monkeypatch.setenv("ROUND_SIM_PARALLEL", "0")
    synthesizer = ComparisonSynthesizer(openai_client=FakeRoundClient())
    result = synthesizer.simulate_rounds(
        event="HBM shortage",
        company_payloads=[_payload("NVIDIA"), _payload("SK hynix")],
        comparison=sample_comparison(),
        interaction_graph=sample_interaction_graph(),
        selected_companies=["NVIDIA", "SK hynix"],
        round_count=2,
        stream_api_output=False,
    )
    client = synthesizer.openai_client
    # round 0 (shock) + 2 interaction rounds
    assert len(result.rounds) == 3
    assert client.move_calls == 2 * 2  # rounds x actors
    assert client.referee_calls == 2


def test_multi_agent_rounds_default_env_count(monkeypatch):
    monkeypatch.setenv("ROUND_SIM_MULTI_AGENT", "1")
    monkeypatch.setenv("ROUND_SIM_PARALLEL", "0")
    monkeypatch.setenv("ROUND_SIM_ROUNDS", "1")
    synthesizer = ComparisonSynthesizer(openai_client=FakeRoundClient())
    result = synthesizer.simulate_rounds(
        event="HBM shortage",
        company_payloads=[_payload("NVIDIA")],
        comparison=sample_comparison(),
        interaction_graph=sample_interaction_graph(),
        selected_companies=["NVIDIA"],
        stream_api_output=False,
    )
    assert len(result.rounds) == 2  # shock + 1
    assert synthesizer.openai_client.move_calls == 1


class TargetingFakeClient(FakeRoundClient):
    """NVIDIA's round-1 move targets SK hynix; capture what each actor receives."""

    def __init__(self):
        super().__init__()
        self.received = {}

    def generate_agent_round_move(self, actor, round_number, moves_that_targeted_you=None, **kwargs):
        self.received.setdefault(round_number, {})[actor] = list(moves_that_targeted_you or [])
        self.move_calls += 1
        affects = ["sk hynix"] if actor == "NVIDIA" else ["nvidia"]
        return AgentRoundMove(
            actor=actor,
            action=f"{actor} r{round_number} strike",
            rationale="private",
            public_signal="signal",
            affects=affects,
            internal_moves=["move"],
            public_messages=[],
            confidence=0.5,
        )


def test_targeted_moves_are_routed_to_the_target_next_round(monkeypatch):
    monkeypatch.setenv("ROUND_SIM_MULTI_AGENT", "1")
    monkeypatch.setenv("ROUND_SIM_PARALLEL", "0")
    synthesizer = ComparisonSynthesizer(openai_client=TargetingFakeClient())
    synthesizer.simulate_rounds(
        event="HBM shortage",
        company_payloads=[_payload("NVIDIA"), _payload("SK hynix")],
        comparison=sample_comparison(),
        interaction_graph=sample_interaction_graph(),
        selected_companies=["NVIDIA", "SK hynix"],
        round_count=2,
        stream_api_output=False,
    )
    received = synthesizer.openai_client.received
    # Round 1: nothing targeted anyone yet.
    assert received[1]["NVIDIA"] == []
    assert received[1]["SK hynix"] == []
    # Round 2: each actor receives the move that targeted them in round 1.
    assert any("NVIDIA r1" in item["action"] for item in received[2]["SK hynix"])
    assert any(item["from"] == "NVIDIA" for item in received[2]["SK hynix"])
    assert any(item["from"] == "SK hynix" for item in received[2]["NVIDIA"])
    # Nobody receives their own move back.
    assert all(item["from"] != "NVIDIA" for item in received[2]["NVIDIA"])


class MessagingFakeClient(FakeRoundClient):
    """NVIDIA messages SK hynix in round 1; SK hynix replies in round 2."""

    def __init__(self):
        super().__init__()
        self.inbox = {}

    def generate_agent_round_move(self, actor, round_number, messages_addressed_to_you=None, **kwargs):
        self.inbox.setdefault(round_number, {})[actor] = list(messages_addressed_to_you or [])
        self.move_calls += 1
        messages, replies = [], []
        if actor == "NVIDIA" and round_number == 1:
            messages = [DirectedPublicMessage(to="SK hynix", message="Reserve HBM for us.")]
        if actor == "SK hynix" and round_number == 2:
            replies = [DirectedPublicMessage(to="NVIDIA", message="Only with prepayment.")]
        return AgentRoundMove(
            actor=actor,
            action=f"{actor} r{round_number} move",
            rationale="private",
            public_signal="signal",
            affects=[],
            internal_moves=["move"],
            public_messages=messages,
            replies=replies,
            confidence=0.5,
        )


def test_replies_complete_a_negotiation_round_trip(monkeypatch):
    monkeypatch.setenv("ROUND_SIM_MULTI_AGENT", "1")
    monkeypatch.setenv("ROUND_SIM_PARALLEL", "0")
    monitor: list[str] = []
    synthesizer = ComparisonSynthesizer(openai_client=MessagingFakeClient())
    synthesizer.simulate_rounds(
        event="HBM shortage",
        company_payloads=[_payload("NVIDIA"), _payload("SK hynix")],
        comparison=sample_comparison(),
        interaction_graph=sample_interaction_graph(),
        selected_companies=["NVIDIA", "SK hynix"],
        round_count=3,
        stream_api_output=False,
        monitor_callback=monitor.append,
    )
    inbox = synthesizer.openai_client.inbox
    # Round 2: SK hynix receives NVIDIA's round-1 message.
    assert any(item["from"] == "NVIDIA" for item in inbox[2]["SK hynix"])
    # Round 3: the reply lands back with the original sender, closing the loop.
    assert any(
        item["from"] == "SK hynix" and "prepayment" in item["message"] for item in inbox[3]["NVIDIA"]
    )
    # An actor that received a message but sent no reply is flagged.
    assert any("unanswered" in line for line in monitor)
