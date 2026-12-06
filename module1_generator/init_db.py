"""Initialize the Visual Task Factory PostgreSQL schema and verify all tables exist."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg2
from psycopg2 import sql

# Ensure project root is importable when executed directly as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import execute_query, execute_sql_file, get_database_url  # noqa: E402

EXPECTED_TABLES = [
    "sales_orders",
    "inventory_stock",
    "support_tickets",
    "visual_tasks",
    "model_evaluations",
    "manual_cases",
    "manual_runs",
]


def ensure_database_exists() -> None:
    """Create the target PostgreSQL database if it does not exist yet."""
    db_url = get_database_url()
    try:
        conn = psycopg2.connect(db_url)
        conn.close()
        return
    except psycopg2.OperationalError as exc:
        if "does not exist" not in str(exc):
            raise

    parsed = urlparse(db_url)
    target_db = parsed.path.lstrip("/")
    if not target_db:
        raise RuntimeError("DATABASE_URL must specify a database name.")

    admin_url = urlunparse(parsed._replace(path="/postgres"))
    print(f"[init_db] Database '{target_db}' does not exist. Creating it...")
    conn = psycopg2.connect(admin_url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db))
            )
    finally:
        conn.close()
    print(f"[init_db] Created database '{target_db}'.")


def init_database() -> None:
    """Execute db/schema.sql and confirm all required tables exist."""
    ensure_database_exists()
    schema_path = PROJECT_ROOT / "db" / "schema.sql"
    print(f"[init_db] Applying schema from: {schema_path}")
    execute_sql_file(schema_path)

    rows = execute_query(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_type = 'BASE TABLE'
        ORDER BY table_name;
        """,
        fetch=True,
    )
    existing_tables = {row[0] for row in (rows or [])}

    missing = [tbl for tbl in EXPECTED_TABLES if tbl not in existing_tables]
    print("\n[init_db] Schema verification:")
    for tbl in EXPECTED_TABLES:
        status = "OK" if tbl in existing_tables else "MISSING"
        print(f"  - {tbl:<20} [{status}]")

    if missing:
        raise RuntimeError(f"Missing expected tables after schema execution: {missing}")

    print(f"\n[init_db] All {len(EXPECTED_TABLES)} tables verified successfully.")


if __name__ == "__main__":
    init_database()
