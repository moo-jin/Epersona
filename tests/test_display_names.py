from app.core.formatter import Formatter
from app.core.schemas import InteractionNode
from app.core.taxonomy import SECTOR_KO, SECTORS, consensus_display_name


def test_every_sector_has_a_short_korean_name():
    for sector_id in SECTORS:
        assert sector_id in SECTOR_KO, f"missing Korean name for {sector_id}"
        assert len(SECTOR_KO[sector_id]) <= 10


def test_consensus_display_name_korean_is_short():
    name = consensus_display_name("utilities", "power_generation", "default")
    assert name == "전력·유틸리티 합의"
    assert len(name) <= 15
    real_estate = consensus_display_name("real_estate", "all", "default")
    assert real_estate == "부동산 합의"


def test_consensus_display_name_english_keeps_full_form():
    name = consensus_display_name("utilities", "power_generation", "english")
    assert "Consensus" in name
    assert "—" in name
    assert consensus_display_name("utilities", "all", "english").endswith("Consensus")


def test_node_label_drops_examples_and_clips():
    node = InteractionNode(
        id="cloud",
        label="Hyperscaler Cloud Buyers (e.g. Amazon, Microsoft, Alphabet)",
        node_type="customer",
        summary="s",
    )
    assert node.label == "Hyperscaler Cloud Buyers"
    long_node = InteractionNode(
        id="x",
        label="가" * 40,
        node_type="other",
        summary="s",
    )
    assert len(long_node.label) <= 28


def test_outlook_arrows_render_korean_by_default():
    arrows_ko = Formatter._OUTLOOK_ARROWS_KO
    assert arrows_ko["strong_up"] == "▲▲ 강한 상승"
    assert set(arrows_ko) == set(Formatter._OUTLOOK_ARROWS)
