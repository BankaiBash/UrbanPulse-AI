"""Lightweight DuckDB connection and read-only health helper."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from app.core.settings import AppSettings, get_settings


def resolve_duckdb_path(settings: AppSettings | None = None, *, create_parent: bool = False) -> Path:
    cfg = settings or get_settings()
    db_path = cfg.resolve_path(cfg.duckdb_path)
    if create_parent:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


@contextmanager
def duckdb_connection(
    settings: AppSettings | None = None,
    *,
    read_only: bool = True,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Yield a managed DuckDB connection (read-only by default for concurrent API safety)."""
    db_path = resolve_duckdb_path(settings, create_parent=not read_only)
    con = duckdb.connect(str(db_path), read_only=read_only)
    try:
        yield con
    finally:
        con.close()


def check_duckdb_health(settings: AppSettings | None = None) -> bool:
    """Verify the existing DuckDB database responds to a read-only probe."""
    db_path = resolve_duckdb_path(settings, create_parent=False)
    if not db_path.exists():
        return False
    try:
        with duckdb_connection(settings, read_only=True) as con:
            rows = con.execute("SELECT 1").fetchall()
            return bool(rows and rows[0][0] == 1)
    except Exception:
        return False
