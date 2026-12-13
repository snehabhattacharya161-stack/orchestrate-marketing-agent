"""Advertisement catalog and delivery record retrieval."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import AdCreative, DeliveryRecord
from .temporal import is_on_or_before


def _split_media_paths(media_path: str | None) -> tuple[str, ...]:
    """Split newline-delimited carousel media paths into a tuple."""
    if not media_path:
        return ()
    return tuple(part.strip() for part in media_path.splitlines() if part.strip())


def _row_to_ad(row: sqlite3.Row) -> AdCreative:
    """Convert a SQLite row from ads into an AdCreative dataclass."""
    raw_media = row["media_path"] or ""
    return AdCreative(
        ad_id=row["ad_id"],
        campaign_id=row["campaign_id"],
        ad_copy=row["ad_copy"],
        cta=row["cta"],
        media_path=raw_media,
        media_files=_split_media_paths(raw_media),
        ad_source=row["ad_source"],
        brand=row["brand"],
    )


def _row_to_delivery(row: sqlite3.Row) -> DeliveryRecord:
    """Convert a SQLite row from delivery_report into a DeliveryRecord."""
    return DeliveryRecord(
        delivery_id=row["delivery_id"],
        scope_id=row["scope_id"],
        delivery_date=row["delivery_date"],
        impressions=row["impressions"],
        clicks=row["clicks"],
        interactions=row["interactions"],
        video_starts=row["video_starts"],
        spend_usd=float(row["spend_usd"]),
        ad_id=row["ad_id"],
    )


def get_ads_for_campaign(db_path: Path | str, campaign_id: str) -> list[AdCreative]:
    """Retrieve all campaign and peer ads associated with a campaign_id."""
    rows = fetch_all(
        db_path,
        "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
        (campaign_id,),
    )
    return [_row_to_ad(row) for row in rows]


def get_ads_by_ids(
    db_path: Path | str,
    ad_ids: Sequence[str],
) -> dict[str, AdCreative]:
    """Retrieve ads indexed by ad_id."""
    unique_ids = sorted(set(ad_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM ads WHERE ad_id IN ({placeholders})",
        unique_ids,
    )
    return {row["ad_id"]: _row_to_ad(row) for row in rows}


def get_deliveries_for_scopes(
    db_path: Path | str,
    scope_ids: Sequence[str],
    as_of: str | None = None,
) -> list[DeliveryRecord]:
    """Retrieve deliveries for the given scope_ids, optionally filtered by delivery_date <= as_of."""
    unique_ids = sorted(set(scope_ids))
    if not unique_ids:
        return []
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders}) ORDER BY delivery_date, delivery_id",
        unique_ids,
    )
    deliveries = [_row_to_delivery(row) for row in rows]
    if as_of is not None:
        deliveries = [d for d in deliveries if is_on_or_before(d.delivery_date, as_of)]
    return deliveries


def get_deliveries_for_ads(
    db_path: Path | str,
    ad_ids: Sequence[str],
    as_of: str | None = None,
) -> list[DeliveryRecord]:
    """Retrieve deliveries for the given ad_ids, optionally filtered by delivery_date <= as_of."""
    unique_ids = sorted(set(ad_ids))
    if not unique_ids:
        return []
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM delivery_report WHERE ad_id IN ({placeholders}) ORDER BY delivery_date, delivery_id",
        unique_ids,
    )
    deliveries = [_row_to_delivery(row) for row in rows]
    if as_of is not None:
        deliveries = [d for d in deliveries if is_on_or_before(d.delivery_date, as_of)]
    return deliveries


def get_deliveries_by_ids(
    db_path: Path | str,
    delivery_ids: Sequence[str],
    as_of: str | None = None,
) -> dict[str, DeliveryRecord]:
    """Retrieve deliveries indexed by delivery_id."""
    unique_ids = sorted(set(delivery_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM delivery_report WHERE delivery_id IN ({placeholders})",
        unique_ids,
    )
    result: dict[str, DeliveryRecord] = {}
    for row in rows:
        rec = _row_to_delivery(row)
        if as_of is None or is_on_or_before(rec.delivery_date, as_of):
            result[rec.delivery_id] = rec
    return result
