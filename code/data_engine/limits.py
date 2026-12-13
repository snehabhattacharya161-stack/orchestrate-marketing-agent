"""Ad-level spend and capacity limit retrieval with temporal cutoff filtering."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import AdLimit
from .temporal import is_on_or_before, parse_iso_date, select_latest_snapshots


def _row_to_limit(row: sqlite3.Row) -> AdLimit:
    """Convert a SQLite row from ad_limits into an AdLimit."""
    max_spend = row["max_spend_usd"]
    return AdLimit(
        limit_id=row["limit_id"],
        scope_id=row["scope_id"],
        ad_id=row["ad_id"],
        max_spend_usd=float(max_spend) if max_spend is not None else None,
        remaining_capacity=row["remaining_capacity"],
        effective_on=row["effective_on"],
        reported_on=row["reported_on"],
        reason=row["reason"],
    )


def get_latest_ad_limits(
    db_path: Path | str,
    scope_ids: Sequence[str],
    as_of: str,
) -> dict[tuple[str, str], AdLimit]:
    """Return latest active AdLimit per (scope_id, ad_id) with reported_on <= as_of and effective_on <= as_of."""
    unique_ids = sorted(set(scope_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM ad_limits WHERE scope_id IN ({placeholders})",
        unique_ids,
    )
    records = [_row_to_limit(row) for row in rows]
    return select_latest_snapshots(
        records=records,
        key_fn=lambda r: (r.scope_id, r.ad_id),
        sort_key_fn=lambda r: (
            parse_iso_date(r.effective_on),
            parse_iso_date(r.reported_on),
            r.limit_id,
        ),
        predicate=lambda r: (
            is_on_or_before(r.reported_on, as_of)
            and is_on_or_before(r.effective_on, as_of)
        ),
    )
