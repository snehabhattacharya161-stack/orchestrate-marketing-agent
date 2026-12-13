"""Typed domain models for marketing requests, evidence records, and metrics."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class MarketingRequest:
    """One row from marketing_requests.csv or sample_marketing_requests.csv."""

    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float


@dataclass(frozen=True)
class CampaignBrief:
    """Parsed metadata and full Markdown text for a campaign brief."""

    campaign_id: str
    title: str
    file_path: Path
    about: str
    primary_metric_text: str
    qualifying_outcome_text: str
    total_budget_text: str
    testing_allowance_text: str
    decision_deadline_text: str
    raw_markdown: str


@dataclass(frozen=True)
class CaseScope:
    """One market/audience/placement scope from case_scopes.sqlite."""

    scope_id: str
    case_id: str | None
    country: str
    region: str | None
    audience: str
    platform: str
    channel: str
    device: str | None
    os: str | None
    language: str | None
    age_band: str | None
    eligible: int | None
    max_spend_usd: float | None

    @property
    def is_client_eligible(self) -> bool:
        """Return True only when this is an eligible client scope."""
        return self.case_id is not None and self.eligible == 1

    @property
    def is_peer_scope(self) -> bool:
        """Return True when this scope belongs to a peer benchmark delivery."""
        return self.case_id is None


@dataclass(frozen=True)
class AdCreative:
    """One advertisement creative record from ads.sqlite."""

    ad_id: str
    campaign_id: str
    ad_copy: str | None
    cta: str | None
    media_path: str
    media_files: tuple[str, ...]
    ad_source: str
    brand: str

    @property
    def is_peer(self) -> bool:
        """Return True when this ad belongs to a peer/competitor."""
        return self.ad_source == "peer"


@dataclass(frozen=True)
class DeliveryRecord:
    """One delivery segment record from delivery_report.sqlite."""

    delivery_id: str
    scope_id: str
    delivery_date: str
    impressions: int
    clicks: int
    interactions: int | None
    video_starts: int | None
    spend_usd: float
    ad_id: str


@dataclass(frozen=True)
class OutcomeReport:
    """One funnel or outcome snapshot from outcome_reports.sqlite."""

    report_id: str
    delivery_id: str
    event: str
    stage: str
    count: int | None
    reported_on: str
    settles_on: str | None
    measurement_definition: str | None

    @property
    def is_pending(self) -> bool:
        """Return True when the count has not settled yet."""
        return self.count is None


@dataclass(frozen=True)
class SecondaryReport:
    """One secondary metric snapshot from secondary_reports.sqlite."""

    report_id: str
    delivery_id: str
    metric: str
    numerator: int | None
    denominator: int | None
    window_days: int
    reported_on: str
    settles_on: str | None

    @property
    def is_pending(self) -> bool:
        """Return True when the numerator has not settled yet."""
        return self.numerator is None


@dataclass(frozen=True)
class AdLimit:
    """One ad-specific spend or capacity limit from ad_limits.sqlite."""

    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: float | None
    remaining_capacity: int | None
    effective_on: str
    reported_on: str
    reason: str


@dataclass(frozen=True)
class ABTestArmRecord:
    """One arm-delivery assignment row from ab_tests.sqlite."""

    comparison_id: str
    arm_id: str
    delivery_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


@dataclass(frozen=True)
class VideoSegmentMetric:
    """One video playback/CTA segment record from video_segment_metrics.sqlite."""

    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: int | None
    reported_on: str


@dataclass(frozen=True)
class PrimaryMetricResult:
    """Calculated primary objective metric for an (ad_id, scope_id) pair."""

    name: str
    value: float | int | None
    unit: str
    status: str
    raw_value: float | int | None = None
    note: str | None = None
    settles_on: str | None = None
    settles_after_deadline: bool | None = None


@dataclass(frozen=True)
class SecondaryMetricResult:
    """Calculated secondary guardrail metric and limit compliance check."""

    name: str
    value: float | None
    unit: str
    status: str
    operator: str
    limit: float
    meets_limit: bool | None
    numerator: int | None = None
    denominator: int | None = None
    window_days: int | None = None
    settles_on: str | None = None
    settles_after_deadline: bool | None = None


@dataclass(frozen=True)
class CapacitySummary:
    """Effective funding eligibility and caps for an (ad_id, scope_id) pair."""

    ad_id: str
    scope_id: str
    fundable: bool
    ineligible_reasons: tuple[str, ...]
    request_budget_usd: float
    scope_max_spend_usd: float | None
    ad_limit_max_spend_usd: float | None
    remaining_capacity: int | None
    effective_max_spend_usd: float
    ad_limit_id: str | None = None
    has_operational_capacity_cap: bool = False
    implied_capacity_spend_cap_usd: float | None = None
    implied_capacity_spend_cap_assumption: str | None = None


@dataclass(frozen=True)
class AdScopeEvaluation:
    """Aggregated evidence, metrics, and capacity for one (ad_id, scope_id)."""

    ad: AdCreative
    scope: CaseScope
    deliveries: tuple[DeliveryRecord, ...]
    spend_usd: float
    qualifying_outcomes: int | None
    outcomes_status: str
    outcome_reports: tuple[OutcomeReport, ...]
    funnel_reports: tuple[OutcomeReport, ...]
    secondary_reports: tuple[SecondaryReport, ...]
    ad_limit: AdLimit | None
    video_segments: tuple[VideoSegmentMetric, ...]
    primary: PrimaryMetricResult
    secondary: SecondaryMetricResult
    capacity: CapacitySummary
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class ABTestComparison:
    """Structured A/B comparison bundling arms, deliveries, and pooled metrics."""

    comparison_id: str
    arms: dict[str, tuple[ABTestArmRecord, ...]]
    deliveries_by_arm: dict[str, tuple[DeliveryRecord, ...]]
    arm_metrics: dict[str, dict[str, object]]
    reported_on: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class AllocationCandidate:
    """A proposed or validated allocation item for budget reconciliation."""

    ad_variant_id: str
    scope_id: str
    allocation_usd: float


@dataclass(frozen=True)
class BudgetReconciliation:
    """Validation result for a set of allocations against request constraints."""

    valid: bool
    budget_usd: float
    total_allocated_usd: float
    unallocated_budget_usd: float
    errors: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class CaseEvidenceBundle:
    """Complete deterministic evidence dossier for one MarketingRequest."""

    request: MarketingRequest
    brief: CampaignBrief | None
    client_scopes: tuple[CaseScope, ...]
    client_evaluations: tuple[AdScopeEvaluation, ...]
    peer_evaluations: tuple[AdScopeEvaluation, ...]
    ab_tests: tuple[ABTestComparison, ...]
    campaign_ads: tuple[AdCreative, ...]
    source_ids: tuple[str, ...]
