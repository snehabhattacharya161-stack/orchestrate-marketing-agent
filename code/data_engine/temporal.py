"""Temporal cutoff filtering and latest-snapshot selection utilities."""

from __future__ import annotations

from datetime import date
from typing import Callable, Iterable, TypeVar


T = TypeVar("T")
K = TypeVar("K")


def parse_iso_date(date_str: str) -> date:
    """Parse and validate a YYYY-MM-DD ISO date string."""
    return date.fromisoformat(date_str.strip())


def is_on_or_before(date_str: str | None, cutoff: str) -> bool:
    """Return True if date_str is non-empty and <= cutoff (YYYY-MM-DD)."""
    if not date_str:
        return False
    return parse_iso_date(date_str) <= parse_iso_date(cutoff)


def is_strictly_after(date_str: str | None, cutoff: str) -> bool:
    """Return True if date_str is non-empty and > cutoff (YYYY-MM-DD)."""
    if not date_str:
        return False
    return parse_iso_date(date_str) > parse_iso_date(cutoff)


def select_latest_snapshots(
    records: Iterable[T],
    key_fn: Callable[[T], K],
    sort_key_fn: Callable[[T], tuple],
    predicate: Callable[[T], bool] | None = None,
) -> dict[K, T]:
    """Filter records by predicate and keep the latest snapshot per key."""
    latest: dict[K, T] = {}
    for record in records:
        if predicate is not None and not predicate(record):
            continue
        key = key_fn(record)
        existing = latest.get(key)
        if existing is None or sort_key_fn(record) > sort_key_fn(existing):
            latest[key] = record
    return latest
