from app.core.demo_scenarios import list_demo_scenarios, load_demo_scenario


def test_bundled_demos_are_listed_with_companies():
    demos = list_demo_scenarios()
    ids = {demo["id"] for demo in demos}
    assert {"power_crunch", "pharma_patent_cliff"}.issubset(ids)
    power = next(demo for demo in demos if demo["id"] == "power_crunch")
    assert power["companies"], "graph company nodes should surface as companies"
    assert power["event_summary"]


def test_demo_payload_matches_result_shape():
    payload = load_demo_scenario("power_crunch")
    assert payload["result_type"] == "multi_company_comparison"
    assert payload["demo"] is True
    assert payload["used_web_search"] is False
    assert payload["interaction_graph"]["nodes"]
    assert payload["round_simulation"]["rounds"]
    assert payload["scenario_branches"]["base_case"]
    assert "# Multi-Company Scenario Comparison" in payload["comparison_markdown"]
    assert payload["company_results"] == []


def test_unknown_demo_returns_none_and_ids_are_sanitized():
    assert load_demo_scenario("no_such_demo") is None
    assert load_demo_scenario("../../etc/passwd") is None


def test_executive_answer_fields_default_empty():
    from app.core.schemas import MultiCompanyComparison, SimulationResponse

    assert SimulationResponse.model_fields["executive_answer"].default == ""
    assert MultiCompanyComparison.model_fields["executive_answer"].default == ""


def test_executive_answer_rules_in_prompts():
    from app.services.openai_client import COMPARISON_SYSTEM_INSTRUCTION, SIMULATION_SYSTEM_INSTRUCTION

    assert "executive_answer" in SIMULATION_SYSTEM_INSTRUCTION
    assert "executive_answer" in COMPARISON_SYSTEM_INSTRUCTION
