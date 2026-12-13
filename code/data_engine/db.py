"""Read-only SQLite connection and query helpers."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence


@contextmanager
def open_readonly_sqlite(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Open a SQLite database in read-only mode with sqlite3.Row row factory."""
    resolved = Path(db_path).resolve()
    uri = f"file:{resolved.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def fetch_all(
    db_path: Path | str,
    query: str,
    params: Sequence[Any] = (),
) -> list[sqlite3.Row]:
    """Execute a read-only SELECT query and return all matching rows."""
    with open_readonly_sqlite(db_path) as conn:
        return conn.execute(query, params).fetchall()


def fetch_one(
    db_path: Path | str,
    query: str,
    params: Sequence[Any] = (),
) -> sqlite3.Row | None:
    """Execute a read-only SELECT query and return the first row or None."""
    with open_readonly_sqlite(db_path) as conn:
        return conn.execute(query, params).fetchone()


def build_in_placeholders(count: int) -> str:
    """Return a comma-separated SQL placeholder string for IN (...) clauses."""
    if count <= 0:
        raise ValueError("count must be positive for IN placeholders")
    return ",".join("?" for _ in range(count))
