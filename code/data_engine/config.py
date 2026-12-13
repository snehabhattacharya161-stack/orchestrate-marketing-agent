"""Configuration and relative path definitions for the marketing data engine."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class DatasetPaths:
    """Resolved paths to all dataset CSVs, SQLite databases, briefs, and media."""

    repo_root: Path
    dataset_dir: Path
    marketing_requests_csv: Path
    sample_marketing_requests_csv: Path
    sample_output_csv: Path
    campaign_briefs_dir: Path
    media_dir: Path
    ads_db: Path
    case_scopes_db: Path
    delivery_report_db: Path
    outcome_reports_db: Path
    secondary_reports_db: Path
    ad_limits_db: Path
    ab_tests_db: Path
    video_segment_metrics_db: Path

    @classmethod
    def from_repo_root(cls, repo_root: Path | str | None = None) -> "DatasetPaths":
        """Build DatasetPaths relative to the repository root."""
        root = Path(repo_root) if repo_root is not None else DEFAULT_REPO_ROOT
        dataset_dir = root / "dataset"
        return cls.from_dataset_dir(dataset_dir, repo_root=root)

    @classmethod
    def from_dataset_dir(
        cls,
        dataset_dir: Path | str,
        repo_root: Path | str | None = None,
    ) -> "DatasetPaths":
        """Build DatasetPaths from an explicit dataset directory (useful for tests)."""
        ds = Path(dataset_dir)
        root = Path(repo_root) if repo_root is not None else ds.parent
        return cls(
            repo_root=root,
            dataset_dir=ds,
            marketing_requests_csv=ds / "marketing_requests.csv",
            sample_marketing_requests_csv=ds / "sample_marketing_requests.csv",
            sample_output_csv=ds / "sample_output.csv",
            campaign_briefs_dir=ds / "campaign_briefs",
            media_dir=ds / "media",
            ads_db=ds / "ads.sqlite",
            case_scopes_db=ds / "case_scopes.sqlite",
            delivery_report_db=ds / "delivery_report.sqlite",
            outcome_reports_db=ds / "outcome_reports.sqlite",
            secondary_reports_db=ds / "secondary_reports.sqlite",
            ad_limits_db=ds / "ad_limits.sqlite",
            ab_tests_db=ds / "ab_tests.sqlite",
            video_segment_metrics_db=ds / "video_segment_metrics.sqlite",
        )
