from __future__ import annotations

from app.core.schemas import ContextBundle, EvidenceItem, EvidenceQualityReport


def evaluate_evidence_quality(
    evidence_items: list[EvidenceItem],
    unknowns: list[str],
) -> EvidenceQualityReport:
    source_count = len(evidence_items)
    high_relevance_count = sum(1 for item in evidence_items if item.relevance == "high")
    medium_relevance_count = sum(1 for item in evidence_items if item.relevance == "medium")
    low_relevance_count = sum(1 for item in evidence_items if item.relevance == "low")
    missing_url_count = sum(1 for item in evidence_items if not item.source_url.strip())
    unknown_count = len([item for item in unknowns if item.strip()])

    seen_urls: set[str] = set()
    duplicate_source_count = 0
    for item in evidence_items:
        url = item.source_url.strip().casefold()
        if not url:
            continue
        if url in seen_urls:
            duplicate_source_count += 1
        seen_urls.add(url)

    score = 0.35
    score += min(source_count, 6) * 0.06
    score += high_relevance_count * 0.05
    score += medium_relevance_count * 0.02
    score -= low_relevance_count * 0.03
    score -= missing_url_count * 0.08
    score -= duplicate_source_count * 0.05
    score -= min(unknown_count, 8) * 0.025
    quality_score = max(0.0, min(1.0, score))

    warnings: list[str] = []
    recommendations: list[str] = []
    if source_count == 0:
        warnings.append("No evidence sources were returned.")
        recommendations.append("Refresh context with web search enabled or add trusted source connectors.")
    if source_count < 3:
        warnings.append("Evidence base is thin.")
        recommendations.append("Collect more independent sources before relying on the simulation.")
    if missing_url_count:
        warnings.append("Some evidence items are missing URLs.")
    if low_relevance_count:
        warnings.append("Some evidence items have low relevance.")
    if unknown_count >= 5:
        warnings.append("Many unknowns remain unresolved.")
        recommendations.append("Treat confidence scores conservatively and run targeted follow-up research.")
    if duplicate_source_count:
        warnings.append("Duplicate source URLs are present.")

    if not recommendations:
        recommendations.append("Evidence coverage is acceptable for exploratory scenario analysis.")

    return EvidenceQualityReport(
        source_count=source_count,
        high_relevance_count=high_relevance_count,
        medium_relevance_count=medium_relevance_count,
        low_relevance_count=low_relevance_count,
        missing_url_count=missing_url_count,
        unknown_count=unknown_count,
        duplicate_source_count=duplicate_source_count,
        quality_score=quality_score,
        warnings=warnings,
        recommendations=recommendations,
    )


def evaluate_context_bundle_quality(context_bundle: ContextBundle) -> EvidenceQualityReport:
    return evaluate_evidence_quality(
        evidence_items=context_bundle.evidence_summary,
        unknowns=context_bundle.unknowns,
    )


def combine_quality_reports(reports: list[EvidenceQualityReport]) -> EvidenceQualityReport:
    if not reports:
        return evaluate_evidence_quality([], [])

    source_count = sum(report.source_count for report in reports)
    high_relevance_count = sum(report.high_relevance_count for report in reports)
    medium_relevance_count = sum(report.medium_relevance_count for report in reports)
    low_relevance_count = sum(report.low_relevance_count for report in reports)
    missing_url_count = sum(report.missing_url_count for report in reports)
    unknown_count = sum(report.unknown_count for report in reports)
    duplicate_source_count = sum(report.duplicate_source_count for report in reports)
    quality_score = sum(report.quality_score for report in reports) / len(reports)
    warnings = []
    recommendations = []
    for report in reports:
        warnings.extend(report.warnings)
        recommendations.extend(report.recommendations)

    return EvidenceQualityReport(
        source_count=source_count,
        high_relevance_count=high_relevance_count,
        medium_relevance_count=medium_relevance_count,
        low_relevance_count=low_relevance_count,
        missing_url_count=missing_url_count,
        unknown_count=unknown_count,
        duplicate_source_count=duplicate_source_count,
        quality_score=quality_score,
        warnings=sorted(set(warnings)),
        recommendations=sorted(set(recommendations)),
    )
