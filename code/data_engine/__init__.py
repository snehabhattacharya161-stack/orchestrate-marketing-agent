"""Public exports for the deterministic marketing data engine."""

from .config import DatasetPaths
from .csv_loader import load_marketing_requests, load_marketing_requests_by_id
from .models import (
    ABTestArmRecord,
    ABTestComparison,
    AdCreative,
    AdLimit,
    AdScopeEvaluation,
    AllocationCandidate,
    BudgetReconciliation,
    CampaignBrief,
    CapacitySummary,
    CaseEvidenceBundle,
    CaseScope,
    DeliveryRecord,
    MarketingRequest,
    OutcomeReport,
    PrimaryMetricResult,
    SecondaryMetricResult,
    SecondaryReport,
    VideoSegmentMetric,
)
from .service import MarketingDataEngine

__all__ = [
    "ABTestArmRecord",
    "ABTestComparison",
    "AdCreative",
    "AdLimit",
    "AdScopeEvaluation",
    "AllocationCandidate",
    "BudgetReconciliation",
    "CampaignBrief",
    "CapacitySummary",
    "CaseEvidenceBundle",
    "CaseScope",
    "DatasetPaths",
    "DeliveryRecord",
    "MarketingDataEngine",
    "MarketingRequest",
    "OutcomeReport",
    "PrimaryMetricResult",
    "SecondaryMetricResult",
    "SecondaryReport",
    "VideoSegmentMetric",
    "load_marketing_requests",
    "load_marketing_requests_by_id",
]
