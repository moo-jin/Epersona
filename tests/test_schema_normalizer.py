from app.core.schemas import CompanyProfile, ScenarioBranches
from app.utils.file_utils import parse_model
from app.utils.schema_normalizer import normalize_schema_keys


def test_normalize_schema_keys_accepts_hyphenated_company_profile_field() -> None:
    payload = {
        "company_name": "TSMC",
        "business_model": "Foundry manufacturing.",
        "revenue_drivers": ["Wafer volume"],
        "major_products": ["Advanced logic"],
        "major_customers": ["Fabless chip designers"],
        "supply-chain_dependencies": ["Semiconductor raw materials at manufacturing sites"],
        "financial_signals": ["Capex intensity"],
        "strategic_priorities": ["Maintain process leadership"],
        "risks": ["Geopolitical exposure"],
        "evidence_summary": [
            {
                "claim": "TSMC manufactures semiconductors for fabless customers.",
                "source_title": "Company overview",
                "source_url": "https://example.com",
                "relevance": "high",
            }
        ],
        "unknowns": ["Exact customer allocation is not public."],
    }

    profile = parse_model(CompanyProfile, payload)

    assert profile.supply_chain_dependencies == ["Semiconductor raw materials at manufacturing sites"]


def test_normalize_schema_keys_keeps_exact_key_when_duplicate_variant_exists() -> None:
    payload = {
        "supply_chain_dependencies": ["Exact value"],
        "supply-chain_dependencies": ["Variant value"],
    }

    assert normalize_schema_keys(payload)["supply_chain_dependencies"] == ["Exact value"]


def test_normalize_schema_keys_maps_policy_supply_shock_alias() -> None:
    branch = {
        "name": "Base",
        "probability": "medium",
        "core_assumption": "Supply remains tight.",
        "trigger_conditions": ["Demand persists"],
        "company_impacts": ["Allocation pressure"],
        "market_implications": ["Pricing stays firm"],
        "early_indicators": ["Lead times"],
    }
    payload = {
        "base_case": branch,
        "upside_case": branch,
        "downside_case": branch,
        "policy/supply_shock_case": branch,
        "key_signposts": ["Packaging capacity"],
        "unknowns": ["Policy timing"],
        "confidence": 0.7,
    }

    scenarios = parse_model(ScenarioBranches, payload)

    assert scenarios.policy_or_supply_shock_case.name == "Base"


def test_coerce_enum_values_repairs_near_misses() -> None:
    from app.core.schemas import InteractionGraph
    from app.utils.schema_normalizer import coerce_enum_values

    schema = InteractionGraph.model_json_schema()
    payload = {
        "event_summary": "s",
        "nodes": [
            {
                "id": "n1",
                "label": "AI market",
                "node_type": "market",
                "value_chain_stage": "Market",
                "importance": "High",
                "summary": "x",
            }
        ],
        "edges": [
            {
                "source": "n1",
                "target": "n1",
                "relationship": "depends on",
                "strength": "Medium",
                "value_flow": "unknown flow kind",
                "rationale": "r",
            }
        ],
        "bottleneck_nodes": ["n1"],
        "leverage_shifts": ["x"],
        "unknowns": ["y"],
        "confidence": 0.5,
    }
    coerced = coerce_enum_values(payload, schema)
    node = coerced["nodes"][0]
    edge = coerced["edges"][0]
    assert node["node_type"] == "market_segment"
    assert node["value_chain_stage"] == "market"
    assert node["importance"] == "high"
    assert edge["relationship"] == "depends_on"
    assert edge["strength"] == "medium"
    assert edge["value_flow"] == "other"
    validated = InteractionGraph.model_validate(coerced)
    assert validated.nodes[0].node_type == "market_segment"


def test_coerce_enum_values_leaves_valid_payloads_untouched() -> None:
    from app.core.schemas import EventEvidence
    from app.utils.schema_normalizer import coerce_enum_values

    payload = {"company_name": "NVIDIA", "event_summary": "fine"}
    assert coerce_enum_values(payload, EventEvidence.model_json_schema()) == payload
