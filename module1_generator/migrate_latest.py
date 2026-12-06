"""Bring a Visual Task Factory database to the latest non-destructive data setup.

This script applies the current schema, seeds any empty business-data tables,
and idempotently generates business-chart and clock tasks. It does not reset
tables or run model APIs.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import execute_query  # noqa: E402
from module1_generator.generate_advanced_tasks import main as generate_advanced_tasks  # noqa: E402
from module1_generator.generate_clock_tasks import generate_clock_tasks  # noqa: E402
from module1_generator.generate_tasks import generate_all_tasks  # noqa: E402
from module1_generator.init_db import init_database  # noqa: E402
from module1_generator.seed_business_data import seed_database  # noqa: E402


def migrate_latest(seed: int = 42) -> int:
    """Apply the latest schema and ensure both task sets are registered."""
    print("[migrate_latest] Applying schema (safe for existing tables)...")
    init_database()

    print(f"[migrate_latest] Seeding empty business tables with seed {seed}...")
    seed_database(reset=False, seed=seed)

    print("[migrate_latest] Generating the original task set idempotently...")
    generate_all_tasks(clear=False, seed=seed)

    print("[migrate_latest] Generating advanced tasks idempotently...")
    generate_advanced_tasks()

    print("[migrate_latest] Generating independent clock-image tasks idempotently...")
    generate_clock_tasks()

    rows = execute_query("SELECT COUNT(*) FROM visual_tasks", fetch=True) or [(0,)]
    task_count = int(rows[0][0])
    if task_count < 60:
        raise RuntimeError(f"Migration finished with {task_count} tasks; expected at least 60.")

    print(f"[migrate_latest] Complete: {task_count} tasks are registered.")
    print("[migrate_latest] Existing benchmark evaluations were left untouched; no model APIs were called.")
    return task_count


if __name__ == "__main__":
    migrate_latest()
