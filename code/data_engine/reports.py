"""Outcome and secondary report retrieval with as_of cutoff and latest-snapshot selection."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import OutcomeReport, SecondaryReport
from .temporal import is_on_or_before, parse_iso_date, select_latest_snapshots


def _row_to_outcome(row: sqlite3.Row) -> OutcomeReport:
    """Convert a SQLite row from outcome_reports into an OutcomeReport."""
    return OutcomeReport(
        report_id=row["report_id"],
        delivery_id=row["delivery_id"],
        event=row["event"],
        stage=row["stage"],
        count=row["count"],
        reported_on=row["reported_on"],
        settles_on=row["settles_on"],
        measurement_definition=row["measurement_definition"],
    )


def _row_to_secondary(row: sqlite3.Row) -> SecondaryReport:
    """Convert a SQLite row from secondary_reports into a SecondaryReport."""
    return SecondaryReport(
        report_id=row["report_id"],
        delivery_id=row["delivery_id"],
        metric=row["metric"],
        numerator=row["numerator"],
        denominator=row["denominator"],
        window_days=row["window_days"],
        reported_on=row["reported_on"],
        settles_on=row["settles_on"],
    )


def get_latest_outcome_reports(
    db_path: Path | str,
    delivery_ids: Sequence[str],
    as_of: str,
) -> dict[tuple[str, str, str], OutcomeReport]:
    """Return latest outcome/funnel snapshot per (delivery_id, event, stage) with reported_on <= as_of."""
    unique_ids = sorted(set(delivery_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders})",
        unique_ids,
    )
    records = [_row_to_outcome(row) for row in rows]
    return select_latest_snapshots(
        records=records,
        key_fn=lambda r: (r.delivery_id, r.event, r.stage),
        sort_key_fn=lambda r: (parse_iso_date(r.reported_on), r.report_id),
        predicate=lambda r: is_on_or_before(r.reported_on, as_of),
    )


def get_latest_secondary_reports(
    db_path: Path | str,
    delivery_ids: Sequence[str],
    as_of: str,
) -> dict[tuple[str, str], SecondaryReport]:
    """Return latest secondary metric snapshot per (delivery_id, metric) with reported_on <= as_of."""
    unique_ids = sorted(set(delivery_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders})",
        unique_ids,
    )
    records = [_row_to_secondary(row) for row in rows]
    return select_latest_snapshots(
        records=records,
        key_fn=lambda r: (r.delivery_id, r.metric),
        sort_key_fn=lambda r: (parse_iso_date(r.reported_on), r.report_id),
        predicate=lambda r: is_on_or_before(r.reported_on, as_of),
    )
