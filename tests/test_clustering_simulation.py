from app.core.controller import AppController
from app.core.schemas import (
    ClusterClassificationResponse,
    CompanyClassification,
    CompetitorLinkResponse,
    EcosystemCluster,
    EcosystemClusterResponse,
    LinkedCompetitor,
    SimulationResponse,
    PressurePoint,
    StrategicAction,
)
from tests.test_prompt_builder import (
    FakeComparator,
    FakePromptBuilder,
    FakeSimulator,
    patch_cache_dirs,
)


class FakeOpenAIClient:
    def __init__(self):
        self.categorize_calls = 0
        self.competitor_calls = 0
        self.ecosystem_calls = 0
        self.consensus_calls = 0
        self.web_search_tool = None

    def categorize_companies_into_clusters(self, company_names, event, **kwargs):
        self.categorize_calls += 1
        classifications = {}
        for name in company_names:
            if name in ["NVIDIA", "SK hynix", "Samsung Electronics", "TSMC"]:
                classifications[name] = CompanyClassification(sector="Semiconductors", stage="core")
            else:
                classifications[name] = CompanyClassification(sector="Cloud", stage="downstream")
        return ClusterClassificationResponse(classifications=classifications)

    def discover_key_competitors(self, companies, classifications_payload, event, **kwargs):
        self.competitor_calls += 1
        return CompetitorLinkResponse(
            competitors=[
                LinkedCompetitor(
                    name="Micron",
                    competes_with="SK hynix",
                    sector="semiconductors_semi_equipment",
                    stage="idm_memory",
                    reason="Direct HBM rival",
                ),
                LinkedCompetitor(
                    name="AMD",
                    competes_with="NVIDIA",
                    sector="semiconductors_semi_equipment",
                    stage="fabless_design",
                    reason="Direct AI GPU rival",
                ),
            ]
        )

    def discover_ecosystem_clusters(self, event, existing_actors, **kwargs):
        self.ecosystem_calls += 1
        return EcosystemClusterResponse(
            clusters=[
                EcosystemCluster(
                    sector="utilities",
                    stage="generation",
                    companies=["NextEra Energy", "Duke Energy"],
                    reason="AI datacenter power demand",
                ),
            ]
        )

    def generate_consensus_simulation(self, sector, stage, companies, event, macro_context, behavior_framework, **kwargs):
        self.consensus_calls += 1
        return SimulationResponse(
            company=f"{sector} ({stage}) Consensus",
            event_summary="Test event summary",
            core_assumption="Consensus core assumptions",
            pressure_points=[PressurePoint(name="Capacity limits", severity="high", reason="Shortage")],
            immediate_response=[StrategicAction(action="Increase capacity", rationale="Demand", expected_effect="More output", risk="None", confidence=0.9)],
            medium_term_strategy=[StrategicAction(action="Diversify suppliers", rationale="Risk", expected_effect="Safety", risk="None", confidence=0.8)],
            long_term_strategy=[StrategicAction(action="Invest in R&D", rationale="Growth", expected_effect="New tech", risk="None", confidence=0.75)],
            likely_public_message="We are working together",
            tradeoffs=["Cost vs speed"],
            second_order_effects=["Prices rise"],
            unknowns=["Duration"],
            overall_confidence=0.85
        )


def test_selected_companies_are_individual_and_competitors_are_linked(tmp_path, monkeypatch):
    patch_cache_dirs(tmp_path, monkeypatch)
    client = FakeOpenAIClient()
    simulator = FakeSimulator()

    controller = AppController(
        prompt_builder=FakePromptBuilder(),
        simulator=simulator,
        comparator=FakeComparator()
    )
    controller.openai_client = client

    companies = ["NVIDIA", "SK hynix", "Samsung Electronics", "TSMC", "Microsoft"]

    result = controller.run_multi_company_comparison(
        company_names=companies,
        event="Severe HBM shortage and demand boom",
        bypass_cache=True,
        stream_api_output=False
    )

    assert client.categorize_calls == 1
    assert client.competitor_calls == 1
    assert client.ecosystem_calls == 1
    # Every selected company is an individual agent — never merged into a cluster.
    assert simulator.calls == 5
    # 2 linked competitors (single-company consensus) + 1 ecosystem sector cluster.
    assert client.consensus_calls == 3
    assert len(result.company_results) == 8
    actor_names = [item.simulation.company for item in result.company_results]
    assert "Micron" in actor_names
    assert "AMD" in actor_names
    # Korean-mode runs use the short Korean consensus display name; english mode
    # keeps the full "Utilities — ... Consensus" form.
    assert any(
        ("Utilities" in name and "Consensus" in name) or ("전력" in name and "합의" in name)
        for name in actor_names
    )
    assert result.comparison is not None
