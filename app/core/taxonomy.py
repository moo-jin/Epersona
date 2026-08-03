from __future__ import annotations

"""Financial-industry classification taxonomy.

Sectors follow the GICS industry-group level so cluster names stay stable across
runs, and each sector carries its own ordered value-chain stage vocabulary.
Every sector stage maps back to one of the seven generic stages that the
interaction-graph canvas already understands.
"""

from dataclasses import dataclass, field


GENERIC_STAGES: tuple[str, ...] = (
    "upstream",
    "core",
    "downstream",
    "external",
    "market",
    "resource",
    "other",
)


@dataclass(frozen=True)
class Stage:
    id: str
    label: str
    generic: str  # one of GENERIC_STAGES


@dataclass(frozen=True)
class Sector:
    id: str
    label: str
    stages: tuple[Stage, ...]
    aliases: tuple[str, ...] = field(default_factory=tuple)


def _s(stage_id: str, label: str, generic: str) -> Stage:
    return Stage(id=stage_id, label=label, generic=generic)


_GENERIC_STAGE_SET: tuple[Stage, ...] = (
    _s("upstream", "Upstream Suppliers", "upstream"),
    _s("core", "Core Operators", "core"),
    _s("downstream", "Downstream / Distribution", "downstream"),
    _s("external", "Regulators & External Actors", "external"),
    _s("market", "End Markets & Demand", "market"),
    _s("resource", "Scarce Resources & Capacity", "resource"),
    _s("other", "Other", "other"),
)


SECTORS: dict[str, Sector] = {
    sector.id: sector
    for sector in (
        Sector(
            id="energy",
            label="Energy",
            aliases=("oil", "gas", "oil & gas", "에너지", "정유"),
            stages=(
                _s("exploration_production", "Exploration & Production", "upstream"),
                _s("oilfield_services_equipment", "Oilfield Services & Equipment", "upstream"),
                _s("midstream_transport_storage", "Midstream Transport & Storage", "core"),
                _s("refining_marketing", "Refining & Marketing", "core"),
                _s("fuel_distribution_retail", "Fuel Distribution & Retail", "downstream"),
                _s("end_demand", "Industrial & Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="materials",
            label="Materials",
            aliases=("chemicals", "mining", "steel", "소재", "화학", "철강"),
            stages=(
                _s("mining_resources", "Mining & Raw Resources", "upstream"),
                _s("processing_refining", "Processing & Refining", "core"),
                _s("specialty_materials_chemicals", "Specialty Materials & Chemicals", "core"),
                _s("distribution", "Distribution & Trading", "downstream"),
                _s("end_industries", "End-Use Industries", "market"),
            ),
        ),
        Sector(
            id="capital_goods",
            label="Capital Goods",
            aliases=("industrials", "machinery", "defense", "aerospace", "산업재", "기계", "방산"),
            stages=(
                _s("component_suppliers", "Component & Material Suppliers", "upstream"),
                _s("machinery_equipment_oem", "Machinery & Equipment OEMs", "core"),
                _s("engineering_construction", "Engineering & Construction", "core"),
                _s("distribution_dealers", "Distribution & Dealers", "downstream"),
                _s("end_industries", "End-Use Industries", "market"),
            ),
        ),
        Sector(
            id="commercial_professional_services",
            label="Commercial & Professional Services",
            aliases=("consulting", "staffing", "professional services"),
            stages=(
                _s("talent_data_inputs", "Talent, Data & Tool Inputs", "upstream"),
                _s("service_providers", "Service Providers", "core"),
                _s("enterprise_clients", "Enterprise Clients", "market"),
            ),
        ),
        Sector(
            id="transportation",
            label="Transportation",
            aliases=("airlines", "shipping", "logistics", "운송", "물류", "해운", "항공"),
            stages=(
                _s("equipment_fuel_suppliers", "Equipment & Fuel Suppliers", "upstream"),
                _s("carriers_operators", "Carriers & Operators", "core"),
                _s("logistics_forwarding", "Logistics & Forwarding", "core"),
                _s("infrastructure_hubs", "Ports, Airports & Infrastructure", "resource"),
                _s("shippers_end_customers", "Shippers & End Customers", "market"),
            ),
        ),
        Sector(
            id="automobiles_components",
            label="Automobiles & Components",
            aliases=("auto", "automotive", "ev", "자동차", "전기차"),
            stages=(
                _s("raw_materials_batteries", "Raw Materials & Battery Cells", "upstream"),
                _s("parts_components", "Parts & Component Suppliers", "upstream"),
                _s("oem_assembly", "Vehicle OEMs & Assembly", "core"),
                _s("dealers_distribution", "Dealers & Distribution", "downstream"),
                _s("mobility_fleet_demand", "Mobility, Fleet & Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="consumer_durables_apparel",
            label="Consumer Durables & Apparel",
            aliases=("apparel", "luxury", "appliances", "의류", "가전"),
            stages=(
                _s("materials_contract_manufacturing", "Materials & Contract Manufacturing", "upstream"),
                _s("brands_design", "Brands & Product Design", "core"),
                _s("retail_distribution", "Retail & Distribution Channels", "downstream"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="consumer_services",
            label="Consumer Services",
            aliases=("hotels", "restaurants", "leisure", "travel", "호텔", "외식", "여행"),
            stages=(
                _s("suppliers_inputs", "Suppliers & Inputs", "upstream"),
                _s("operators_platforms", "Operators & Booking Platforms", "core"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="consumer_discretionary_retail",
            label="Consumer Discretionary Distribution & Retail",
            aliases=("e-commerce", "ecommerce", "retail", "이커머스", "유통"),
            stages=(
                _s("brands_suppliers", "Brands & Merchandise Suppliers", "upstream"),
                _s("retail_platforms", "Retailers & Marketplaces", "core"),
                _s("logistics_fulfillment", "Logistics & Fulfillment", "resource"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="consumer_staples_retail",
            label="Consumer Staples Distribution & Retail",
            aliases=("grocery", "supermarket", "마트", "편의점"),
            stages=(
                _s("producers_suppliers", "Producers & Suppliers", "upstream"),
                _s("retail_chains", "Retail Chains & Wholesalers", "core"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="food_beverage_tobacco",
            label="Food, Beverage & Tobacco",
            aliases=("food", "beverage", "식품", "음료"),
            stages=(
                _s("agriculture_ingredients", "Agriculture & Ingredients", "upstream"),
                _s("processing_brands", "Processing & Brand Owners", "core"),
                _s("packaging", "Packaging & Bottling", "resource"),
                _s("retail_channels", "Retail & Foodservice Channels", "downstream"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="household_personal_products",
            label="Household & Personal Products",
            aliases=("cosmetics", "beauty", "화장품", "생활용품"),
            stages=(
                _s("ingredients_packaging", "Ingredients & Packaging", "upstream"),
                _s("brands_manufacturing", "Brands & Manufacturing", "core"),
                _s("retail_channels", "Retail & Online Channels", "downstream"),
                _s("consumers", "Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="health_care_equipment_services",
            label="Health Care Equipment & Services",
            aliases=("medical devices", "hospitals", "의료기기", "병원"),
            stages=(
                _s("component_suppliers", "Component & Material Suppliers", "upstream"),
                _s("device_manufacturers", "Device & Equipment Makers", "core"),
                _s("distributors", "Distributors & GPOs", "downstream"),
                _s("providers_payers", "Providers & Payers", "market"),
                _s("regulators", "Health Regulators", "external"),
            ),
        ),
        Sector(
            id="pharma_biotech_life_sciences",
            label="Pharmaceuticals, Biotechnology & Life Sciences",
            aliases=("pharma", "biotech", "제약", "바이오"),
            stages=(
                _s("research_discovery", "Research & Discovery", "upstream"),
                _s("clinical_cro", "Clinical Development & CROs", "upstream"),
                _s("api_cdmo_manufacturing", "API & CDMO Manufacturing", "resource"),
                _s("pharma_biotech", "Pharma & Biotech Owners", "core"),
                _s("distribution_pbm", "Distribution & PBMs", "downstream"),
                _s("providers_payers", "Providers, Payers & Patients", "market"),
                _s("regulators", "Drug Regulators", "external"),
            ),
        ),
        Sector(
            id="banks",
            label="Banks",
            aliases=("bank", "은행"),
            stages=(
                _s("funding_depositors", "Funding & Depositors", "upstream"),
                _s("banks_lenders", "Banks & Lenders", "core"),
                _s("borrowers_corporates", "Borrowers & Corporates", "market"),
                _s("regulators", "Financial Regulators & Central Banks", "external"),
            ),
        ),
        Sector(
            id="financial_services",
            label="Financial Services",
            aliases=("asset management", "payments", "fintech", "증권", "핀테크", "결제"),
            stages=(
                _s("market_infrastructure", "Exchanges & Market Infrastructure", "resource"),
                _s("asset_managers_brokers", "Asset Managers & Brokers", "core"),
                _s("payment_networks", "Payment Networks & Processors", "core"),
                _s("corporate_retail_clients", "Corporate & Retail Clients", "market"),
                _s("regulators", "Financial Regulators", "external"),
            ),
        ),
        Sector(
            id="insurance",
            label="Insurance",
            aliases=("insurer", "보험"),
            stages=(
                _s("reinsurers", "Reinsurers & Capital Providers", "upstream"),
                _s("carriers", "Insurance Carriers", "core"),
                _s("brokers_agents", "Brokers & Agents", "downstream"),
                _s("policyholders", "Policyholders", "market"),
            ),
        ),
        Sector(
            id="software_services",
            label="Software & Services",
            aliases=("software", "saas", "it services", "internet", "cloud", "hyperscaler", "소프트웨어", "인터넷", "클라우드"),
            stages=(
                _s("cloud_infrastructure", "Cloud & Compute Infrastructure", "resource"),
                _s("platform_infrastructure_software", "Platform & Infrastructure Software", "upstream"),
                _s("application_saas", "Application & SaaS Vendors", "core"),
                _s("it_services_integrators", "IT Services & Integrators", "downstream"),
                _s("enterprise_end_users", "Enterprise & Consumer End Users", "market"),
            ),
        ),
        Sector(
            id="tech_hardware_equipment",
            label="Technology Hardware & Equipment",
            aliases=("hardware", "electronics", "smartphones", "전자", "하드웨어"),
            stages=(
                _s("components_semis", "Components & Semiconductors", "upstream"),
                _s("ems_odm_assembly", "EMS / ODM Assembly", "upstream"),
                _s("oem_devices", "Device OEMs", "core"),
                _s("distribution_channels", "Distribution & Channels", "downstream"),
                _s("enterprise_consumer_demand", "Enterprise & Consumer Demand", "market"),
            ),
        ),
        Sector(
            id="semiconductors_semi_equipment",
            label="Semiconductors & Semiconductor Equipment",
            aliases=("semiconductor", "semis", "chips", "chip", "foundry", "반도체", "파운드리"),
            stages=(
                _s("eda_ip", "EDA & IP", "upstream"),
                _s("semi_materials", "Materials & Wafers", "upstream"),
                _s("semi_equipment", "Semiconductor Equipment", "upstream"),
                _s("fabless_design", "Fabless Design", "core"),
                _s("foundry", "Foundry", "core"),
                _s("idm_memory", "IDM & Memory", "core"),
                _s("osat_test_packaging", "OSAT, Test & Packaging", "downstream"),
                _s("distribution", "Distribution", "downstream"),
                _s("end_demand_devices_cloud", "End Demand (Devices, Auto, Cloud & AI)", "market"),
            ),
        ),
        Sector(
            id="telecom_services",
            label="Telecommunication Services",
            aliases=("telecom", "carrier", "통신"),
            stages=(
                _s("network_equipment_suppliers", "Network Equipment Suppliers", "upstream"),
                _s("tower_fiber_infrastructure", "Tower, Fiber & Spectrum Infrastructure", "resource"),
                _s("carriers_operators", "Carriers & Operators", "core"),
                _s("subscribers", "Enterprise & Consumer Subscribers", "market"),
                _s("regulators", "Telecom Regulators", "external"),
            ),
        ),
        Sector(
            id="media_entertainment",
            label="Media & Entertainment",
            aliases=("media", "gaming", "streaming", "entertainment", "미디어", "게임", "엔터"),
            stages=(
                _s("content_ip_studios", "Content, IP & Studios", "upstream"),
                _s("aggregation_platforms", "Platforms & Aggregators", "core"),
                _s("distribution_networks", "Distribution Networks", "downstream"),
                _s("advertisers_audiences", "Advertisers & Audiences", "market"),
            ),
        ),
        Sector(
            id="utilities",
            label="Utilities",
            aliases=("power", "electricity", "유틸리티", "전력"),
            stages=(
                _s("fuel_generation_inputs", "Fuel & Generation Inputs", "upstream"),
                _s("generation", "Power Generation", "core"),
                _s("transmission_distribution", "Transmission & Distribution", "core"),
                _s("retail_customers", "Retail & Industrial Customers", "market"),
                _s("regulators", "Energy Regulators", "external"),
            ),
        ),
        Sector(
            id="real_estate",
            label="Real Estate Management & Development",
            aliases=("reit", "property", "부동산", "리츠"),
            stages=(
                _s("construction_development", "Construction & Development", "upstream"),
                _s("owners_operators_reits", "Owners, Operators & REITs", "core"),
                _s("brokers_managers", "Brokers & Property Managers", "downstream"),
                _s("tenants", "Tenants & Occupier Demand", "market"),
            ),
        ),
        Sector(
            id="general",
            label="General / Unclassified",
            aliases=("unknown", "misc", "기타"),
            stages=_GENERIC_STAGE_SET,
        ),
    )
}


def _normalize_token(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


_SECTOR_LOOKUP: dict[str, str] = {}
for _sector in SECTORS.values():
    _SECTOR_LOOKUP[_normalize_token(_sector.id)] = _sector.id
    _SECTOR_LOOKUP[_normalize_token(_sector.label)] = _sector.id
    for _alias in _sector.aliases:
        _SECTOR_LOOKUP[_normalize_token(_alias)] = _sector.id


def normalize_sector(raw: str) -> str:
    """Map free-form sector text to a canonical sector id (fallback: general)."""
    token = _normalize_token(raw or "")
    if not token:
        return "general"
    if token in _SECTOR_LOOKUP:
        return _SECTOR_LOOKUP[token]
    for key, sector_id in _SECTOR_LOOKUP.items():
        if key and (key in token or token in key):
            return sector_id
    return "general"


def stages_for(sector_id: str) -> tuple[Stage, ...]:
    sector = SECTORS.get(sector_id) or SECTORS["general"]
    return sector.stages


def normalize_stage(sector_id: str, raw: str) -> str:
    """Map free-form stage text to a stage id valid for the sector."""
    token = _normalize_token(raw or "")
    stages = stages_for(sector_id)
    for stage in stages:
        if token in (_normalize_token(stage.id), _normalize_token(stage.label)):
            return stage.id
    if raw in GENERIC_STAGES:
        # Generic answer for a sector-specific chain: keep the first stage with
        # that generic bucket so cluster keys stay within the sector vocabulary.
        for stage in stages:
            if stage.generic == raw:
                return stage.id
        return raw
    for stage in stages:
        if token and (_normalize_token(stage.label) in token or token in _normalize_token(stage.label)):
            return stage.id
    return "other"


def generic_stage_for(sector_id: str, stage_id: str) -> str:
    for stage in stages_for(sector_id):
        if stage.id == stage_id:
            return stage.generic
    return stage_id if stage_id in GENERIC_STAGES else "other"


def sector_label(sector_id: str) -> str:
    sector = SECTORS.get(sector_id)
    return sector.label if sector else sector_id


def stage_label(sector_id: str, stage_id: str) -> str:
    for stage in stages_for(sector_id):
        if stage.id == stage_id:
            return stage.label
    return stage_id


# Short Korean display names for UI surfaces (node labels, actor names).
# The full English taxonomy labels stay in prompts and detail panels.
SECTOR_KO: dict[str, str] = {
    "energy": "에너지",
    "materials": "소재",
    "capital_goods": "자본재·건설",
    "commercial_professional_services": "기업 서비스",
    "transportation": "운송·물류",
    "automobiles_components": "자동차",
    "consumer_durables_apparel": "내구재·의류",
    "consumer_services": "소비자 서비스",
    "consumer_discretionary_retail": "소매·유통",
    "consumer_staples_retail": "필수소비재 유통",
    "food_beverage_tobacco": "식음료",
    "household_personal_products": "생활용품",
    "health_care_equipment_services": "의료기기·서비스",
    "pharma_biotech_life_sciences": "제약·바이오",
    "banks": "은행",
    "financial_services": "금융 서비스",
    "insurance": "보험",
    "software_services": "소프트웨어",
    "tech_hardware_equipment": "IT 하드웨어",
    "semiconductors_semi_equipment": "반도체",
    "telecom_services": "통신",
    "media_entertainment": "미디어",
    "utilities": "전력·유틸리티",
    "real_estate": "부동산",
    "general": "일반",
}


def consensus_display_name(sector_id: str, stage_id: str = "all", language: str = "default") -> str:
    """Actor/display name for a sector consensus cluster.

    Korean-mode names stay short (<=15 chars) so canvas labels and round logs remain
    readable; the precise English sector/stage wording lives in summaries and panels.
    """
    if language == "english":
        if stage_id and stage_id != "all":
            return f"{sector_label(sector_id)} — {stage_label(sector_id, stage_id)} Consensus"
        return f"{sector_label(sector_id)} Consensus"
    korean = SECTOR_KO.get(sector_id) or sector_label(sector_id)
    return f"{korean} 합의"


# Canonical demand-side buyer groups (customer / market_segment nodes).
# A "customer" node is a purchasing-decision group anchored by real companies;
# a "market_segment" is an end-demand market; neither is a vague abstraction.
DEMAND_ARCHETYPES: dict[str, dict] = {
    "hyperscaler_cloud_buyers": {
        "label": "Hyperscaler Cloud Buyers",
        "examples": ["Amazon", "Microsoft", "Alphabet", "Meta"],
        "buys": "AI accelerators, HBM-backed compute, datacenter capacity, grid power",
    },
    "enterprise_it_buyers": {
        "label": "Enterprise IT Buyers",
        "examples": ["JPMorgan", "Walmart", "Siemens"],
        "buys": "servers, SaaS, cloud services",
    },
    "consumer_electronics_oems": {
        "label": "Consumer Electronics OEMs",
        "examples": ["Apple", "Samsung Electronics", "Xiaomi"],
        "buys": "mobile DRAM/NAND, application processors, displays",
    },
    "auto_oems": {
        "label": "Automotive OEMs",
        "examples": ["Toyota", "Volkswagen", "Hyundai", "Tesla"],
        "buys": "MCUs, power semis, batteries, sensors",
    },
    "telecom_operators": {
        "label": "Telecom Operators",
        "examples": ["Verizon", "SK Telecom", "Deutsche Telekom"],
        "buys": "network equipment, spectrum, fiber",
    },
    "governments_defense": {
        "label": "Governments & Defense Buyers",
        "examples": ["US DoD", "EU governments"],
        "buys": "secure compute, defense systems, subsidized fabs",
    },
}

# Canonical physical bottleneck assets (resource nodes). A resource node is the
# scarce ASSET/CAPACITY itself — never the company that owns it (owners are
# company nodes connected by supplies_to/constrains edges).
RESOURCE_ARCHETYPES: dict[str, dict] = {
    "hbm_capacity": {"label": "HBM Capacity", "holders": ["SK hynix", "Samsung Electronics", "Micron"]},
    "advanced_packaging_capacity": {"label": "Advanced Packaging (CoWoS/TSV) Capacity", "holders": ["TSMC", "ASE"]},
    "leading_edge_fab_capacity": {"label": "Leading-edge Fab Capacity (<=3nm)", "holders": ["TSMC", "Samsung Foundry"]},
    "euv_lithography_tools": {"label": "EUV Lithography Tools", "holders": ["ASML"]},
    "grid_power_interconnect": {"label": "Grid Power & Interconnection Queue", "holders": ["utilities", "grid operators"]},
    "datacenter_construction": {"label": "Datacenter Land & Construction Capacity", "holders": ["E&C firms", "REITs"]},
    "critical_minerals": {"label": "Critical Minerals (lithium, rare earths, gallium)", "holders": ["miners", "refiners"]},
    "skilled_talent": {"label": "Specialized Engineering Talent", "holders": []},
}


def archetype_prompt_block() -> str:
    """Render standard customer/resource vocabularies for graph-building prompts."""
    lines = ["Customer / market archetypes (use these names; anchor with example companies):"]
    for item in DEMAND_ARCHETYPES.values():
        lines.append(f"- {item['label']} (e.g. {', '.join(item['examples'][:3])}): buys {item['buys']}")
    lines.append("Resource archetypes (the scarce asset itself, NEVER its owner company):")
    for item in RESOURCE_ARCHETYPES.values():
        holders = ", ".join(item["holders"][:3]) if item["holders"] else "n/a"
        lines.append(f"- {item['label']} (held by: {holders})")
    return "\n".join(lines)


def classification_prompt_block() -> str:
    """Render the taxonomy as prompt text for the classification model."""
    lines: list[str] = []
    for sector in SECTORS.values():
        stage_ids = ", ".join(stage.id for stage in sector.stages)
        lines.append(f"- {sector.id} ({sector.label}): stages = [{stage_ids}]")
    return "\n".join(lines)
