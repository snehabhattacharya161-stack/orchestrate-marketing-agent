"""CSV loaders for marketing requests and sample outputs."""

from __future__ import annotations

import csv
from pathlib import Path

from .models import MarketingRequest


def _parse_optional_float(value: str | None) -> float | None:
    """Convert an optional CSV numeric string to float, or None when empty."""
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    return float(stripped)


def _row_to_request(row: dict[str, str]) -> MarketingRequest:
    """Parse one CSV dictionary row into a MarketingRequest."""
    return MarketingRequest(
        case_id=row["case_id"].strip(),
        campaign_id=row["campaign_id"].strip(),
        question=row["question"],
        as_of=row["as_of"].strip(),
        decision_deadline=row["decision_deadline"].strip(),
        budget_usd=float(row["budget_usd"]),
        objective=row["objective"].strip(),
        success_event=row["success_event"].strip(),
        outcome_value_usd=_parse_optional_float(row.get("outcome_value_usd")),
        incentive_cost_usd=_parse_optional_float(row.get("incentive_cost_usd")),
        secondary_metric=row["secondary_metric"].strip(),
        secondary_operator=row["secondary_operator"].strip(),
        secondary_limit_pct=float(row["secondary_limit_pct"]),
    )


def load_marketing_requests(csv_path: Path | str) -> list[MarketingRequest]:
    """Load all MarketingRequest rows from a CSV file in file order."""
    path = Path(csv_path)
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [_row_to_request(row) for row in reader]


def load_marketing_requests_by_id(csv_path: Path | str) -> dict[str, MarketingRequest]:
    """Load MarketingRequest rows indexed by case_id."""
    return {req.case_id: req for req in load_marketing_requests(csv_path)}
