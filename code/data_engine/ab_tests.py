"""A/B test retrieval from ab_tests.sqlite."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import ABTestArmRecord
from .temporal import is_on_or_before


def _row_to_ab_arm(row: sqlite3.Row) -> ABTestArmRecord:
    """Convert a SQLite row from ab_tests into an ABTestArmRecord."""
    return ABTestArmRecord(
        comparison_id=row["comparison_id"],
        arm_id=row["arm_id"],
        delivery_id=row["delivery_id"],
        assignment_method=row["assignment_method"],
        changed_element=row["changed_element"],
        held_fixed=row["held_fixed"],
        reported_on=row["reported_on"],
    )


def get_ab_tests_for_deliveries(
    db_path: Path | str,
    delivery_ids: Sequence[str],
    as_of: str,
) -> dict[str, dict[str, tuple[ABTestArmRecord, ...]]]:
    """Retrieve full A/B comparisons touched by delivery_ids and reported_on <= as_of.

    Returns {comparison_id: {arm_id: (ABTestArmRecord, ...)}}.
    """
    unique_ids = sorted(set(delivery_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    comp_rows = fetch_all(
        db_path,
        f"SELECT DISTINCT comparison_id FROM ab_tests WHERE delivery_id IN ({placeholders})",
        unique_ids,
    )
    comp_ids = sorted({row["comparison_id"] for row in comp_rows})
    if not comp_ids:
        return {}

    comp_placeholders = build_in_placeholders(len(comp_ids))
    all_rows = fetch_all(
        db_path,
        f"SELECT * FROM ab_tests WHERE comparison_id IN ({comp_placeholders}) ORDER BY comparison_id, arm_id, delivery_id",
        comp_ids,
    )

    grouped: dict[str, dict[str, list[ABTestArmRecord]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in all_rows:
        rec = _row_to_ab_arm(row)
        if is_on_or_before(rec.reported_on, as_of):
            grouped[rec.comparison_id][rec.arm_id].append(rec)

    return {
        comp_id: {arm_id: tuple(arms) for arm_id, arms in sorted(arm_map.items())}
        for comp_id, arm_map in sorted(grouped.items())
    }
