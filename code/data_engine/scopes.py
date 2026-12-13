"""Case and scope retrieval from case_scopes.sqlite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Sequence

from .db import build_in_placeholders, fetch_all
from .models import CaseScope


def _row_to_scope(row: sqlite3.Row) -> CaseScope:
    """Convert a SQLite row from case_scopes into a CaseScope dataclass."""
    return CaseScope(
        scope_id=row["scope_id"],
        case_id=row["case_id"],
        country=row["country"],
        region=row["region"],
        audience=row["audience"],
        platform=row["platform"],
        channel=row["channel"],
        device=row["device"],
        os=row["os"],
        language=row["language"],
        age_band=row["age_band"],
        eligible=row["eligible"],
        max_spend_usd=row["max_spend_usd"],
    )


def get_scopes_for_case(db_path: Path | str, case_id: str) -> list[CaseScope]:
    """Retrieve all client scopes (both eligible and ineligible) for a case_id."""
    rows = fetch_all(
        db_path,
        "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
        (case_id,),
    )
    return [_row_to_scope(row) for row in rows]


def get_scopes_by_ids(
    db_path: Path | str,
    scope_ids: Sequence[str],
) -> dict[str, CaseScope]:
    """Retrieve scopes indexed by scope_id for the given scope_ids."""
    unique_ids = sorted(set(scope_ids))
    if not unique_ids:
        return {}
    placeholders = build_in_placeholders(len(unique_ids))
    rows = fetch_all(
        db_path,
        f"SELECT * FROM case_scopes WHERE scope_id IN ({placeholders})",
        unique_ids,
    )
    return {row["scope_id"]: _row_to_scope(row) for row in rows}
