"""Video segment playback and CTA metric retrieval."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import VideoSegmentMetric
from .temporal import is_on_or_before


def _row_to_video_segment(row: sqlite3.Row) -> VideoSegmentMetric:
    """Convert a SQLite row from video_segment_metrics into a VideoSegmentMetric."""
    return VideoSegmentMetric(
        segment_report_id=row["segment_report_id"],
        delivery_id=row["delivery_id"],
        segment_start_ms=row["segment_start_ms"],
        segment_end_ms=row["segment_end_ms"],
        playbacks_at_start=row["playbacks_at_start"],
        playbacks_at_end=row["playbacks_at_end"],
        cta_clicks=row["cta_clicks"],
        reported_on=row["reported_on"],
    )


def get_video_segments_for_deliveries(
    db_path: Path | str,
    delivery_ids: Sequence[str],
    as_of: str,
) -> dict[str, tuple[VideoSegmentMetric, ...]]:
    """Retrieve video segment metrics per delivery_id with reported_on <= as_of."""
    unique_ids = sorted(set(delivery_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"""
        SELECT * FROM video_segment_metrics
        WHERE delivery_id IN ({placeholders})
        ORDER BY delivery_id, segment_start_ms, segment_end_ms, segment_report_id
        """,
        unique_ids,
    )
    grouped: dict[str, list[VideoSegmentMetric]] = defaultdict(list)
    for row in rows:
        rec = _row_to_video_segment(row)
        if is_on_or_before(rec.reported_on, as_of):
            grouped[rec.delivery_id].append(rec)
    return {did: tuple(items) for did, items in grouped.items()}
