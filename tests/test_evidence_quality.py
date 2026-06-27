from app.core.evidence_quality import evaluate_context_bundle_quality, evaluate_evidence_quality
from app.core.schemas import EvidenceItem
from tests.test_formatter import sample_context_bundle


def test_evidence_quality_scores_sources_and_unknowns() -> None:
    report = evaluate_evidence_quality(
        [
            EvidenceItem(
                claim="Claim A",
                source_title="Source A",
                source_url="https://example.com/a",
                relevance="high",
            ),
            EvidenceItem(
                claim="Claim B",
                source_title="Source B",
                source_url="https://example.com/a",
                relevance="low",
            ),
        ],
        ["Unknown A", "Unknown B"],
    )

    assert report.source_count == 2
    assert report.high_relevance_count == 1
    assert report.low_relevance_count == 1
    assert report.duplicate_source_count == 1
    assert report.unknown_count == 2
    assert report.warnings


def test_context_bundle_quality_uses_context_evidence() -> None:
    report = evaluate_context_bundle_quality(sample_context_bundle())

    assert report.source_count == 1
    assert report.high_relevance_count == 1
    assert report.quality_score > 0
