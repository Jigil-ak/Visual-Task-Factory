"""Shared PostgreSQL database utilities for Visual Task Factory."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence, Union

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from psycopg2.extensions import connection as PgConnection
from psycopg2.extras import RealDictCursor, execute_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def get_database_url() -> str:
    """Return DATABASE_URL from the environment or raise a clear error."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is not set. Create a .env file at the project root "
            "with DATABASE_URL=postgresql://user:password@host:port/dbname"
        )
    return database_url


def get_connection() -> PgConnection:
    """Create and return a new psycopg2 connection to PostgreSQL."""
    return psycopg2.connect(get_database_url())


@contextmanager
def db_connection() -> Iterator[PgConnection]:
    """Context manager yielding a psycopg2 connection that commits and closes cleanly."""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def execute_query(
    query: str,
    params: Optional[Union[Sequence[Any], dict[str, Any]]] = None,
    fetch: bool = False,
    as_dict: bool = False,
) -> Optional[list[Any]]:
    """Execute a SQL statement with optional parameters and optional row fetching.

    Args:
        query: Parameterized SQL statement.
        params: Optional tuple/list/dict of SQL parameters.
        fetch: If True, fetch and return all result rows.
        as_dict: If True (with fetch=True), return rows as dictionaries.

    Returns:
        List of rows when fetch=True, otherwise None.
    """
    cursor_factory = RealDictCursor if as_dict else None
    with db_connection() as conn:
        with conn.cursor(cursor_factory=cursor_factory) as cur:
            cur.execute(query, params)
            if fetch:
                rows = cur.fetchall()
                return [dict(r) for r in rows] if as_dict else rows
    return None


def execute_batch_values(
    query: str,
    rows: Sequence[Sequence[Any]],
    page_size: int = 500,
) -> None:
    """Bulk-insert rows efficiently using psycopg2.extras.execute_values."""
    if not rows:
        return
    with db_connection() as conn:
        with conn.cursor() as cur:
            execute_values(cur, query, rows, page_size=page_size)


def fetch_dataframe(
    query: str,
    params: Optional[Union[Sequence[Any], dict[str, Any]]] = None,
) -> pd.DataFrame:
    """Execute a SELECT query and return the results as a Pandas DataFrame."""
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            columns = [desc[0] for desc in cur.description] if cur.description else []
            rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)


def execute_sql_file(sql_path: Union[str, Path]) -> None:
    """Execute all SQL statements in the specified .sql file."""
    path = Path(sql_path)
    if not path.exists():
        raise FileNotFoundError(f"SQL file not found: {path}")
    sql_text = path.read_text(encoding="utf-8")
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_text)
