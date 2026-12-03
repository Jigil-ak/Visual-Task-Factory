"""Seed synthetic enterprise data for Apex Retail Corp into PostgreSQL."""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from faker import Faker

# Ensure project root is importable when executed directly as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import execute_batch_values, execute_query  # noqa: E402

REGIONS = ["North", "South", "East", "West"]
REGION_WEIGHTS = [0.36, 0.24, 0.14, 0.26]  # North leads clearly, East trails

CATEGORIES = ["Electronics", "Furniture", "Apparel", "Home", "Sports"]
CATEGORY_WEIGHTS = [0.30, 0.20, 0.22, 0.15, 0.13]

CATEGORY_CATALOG = {
    "Electronics": [
        ("Apex 4K Monitor", 380.0, 0.28),
        ("Wireless Noise-Canceling Headphones", 190.0, 0.34),
        ("Mechanical Pro Keyboard", 125.0, 0.40),
        ("USB-C Docking Station", 145.0, 0.36),
        ("Smart Home Hub", 110.0, 0.32),
    ],
    "Furniture": [
        ("Ergonomic Mesh Chair", 320.0, 0.30),
        ("Standing Desk Frame", 440.0, 0.26),
        ("Modular Bookshelf", 185.0, 0.35),
        ("Acoustic Office Pod", 650.0, 0.24),
        ("Minimalist Side Table", 95.0, 0.38),
    ],
    "Apparel": [
        ("Performance Tech Jacket", 115.0, 0.46),
        ("Merino Travel Sweater", 85.0, 0.48),
        ("All-Weather Chino Pants", 72.0, 0.44),
        ("Breathable Running Tee", 38.0, 0.52),
        ("Thermal Commuter Vest", 92.0, 0.45),
    ],
    "Home": [
        ("Air Purifier HEPA Pro", 210.0, 0.31),
        ("Espresso Barista Brewer", 275.0, 0.29),
        ("Weighted Cotton Throw", 68.0, 0.42),
        ("Smart LED Floor Lamp", 98.0, 0.39),
        ("Ceramic Cookware Set", 165.0, 0.35),
    ],
    "Sports": [
        ("Adjustable Dumbbell Pair", 230.0, 0.30),
        ("Carbon Trail Running Shoes", 145.0, 0.38),
        ("Insulated Hydration Pack", 58.0, 0.45),
        ("Pro Yoga Alignment Mat", 64.0, 0.47),
        ("GPS Fitness Watch", 260.0, 0.29),
    ],
}

# 12-month window spanning 2025-2026 with realistic seasonal multipliers
MONTH_WINDOW = [
    (2025, 5, 0.85),
    (2025, 6, 0.92),
    (2025, 7, 0.95),
    (2025, 8, 1.02),
    (2025, 9, 1.08),
    (2025, 10, 1.15),
    (2025, 11, 1.48),  # Holiday peak
    (2025, 12, 1.62),  # Year-end peak
    (2026, 1, 0.78),   # Post-holiday dip
    (2026, 2, 0.82),
    (2026, 3, 1.04),
    (2026, 4, 1.12),
]

WAREHOUSES = ["WH-Alpha", "WH-Beta", "WH-Gamma"]
WAREHOUSE_STOCK_MULTIPLIER = {
    "WH-Alpha": 1.45,
    "WH-Beta": 1.00,
    "WH-Gamma": 0.62,
}

DEPARTMENTS = ["Billing", "Technical", "Shipping", "Returns"]
DEPT_WEIGHTS = [0.22, 0.34, 0.28, 0.16]
DEPT_RESOLUTION_BASE = {
    "Billing": 6.5,
    "Technical": 22.0,
    "Shipping": 12.5,
    "Returns": 15.0,
}

PRIORITIES = ["Low", "Medium", "High", "Critical"]
PRIORITY_WEIGHTS = [0.28, 0.38, 0.23, 0.11]
PRIORITY_RESOLUTION_MULT = {
    "Low": 1.35,
    "Medium": 1.00,
    "High": 0.72,
    "Critical": 0.45,
}


def _random_date_in_month(year: int, month: int, rng: random.Random) -> date:
    """Return a random calendar date within the given year and month."""
    start = date(year, month, 1)
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    num_days = (next_month - start).days
    return start + timedelta(days=rng.randrange(num_days))


def generate_sales_orders(n_rows: int, rng: random.Random, fake: Faker) -> list[tuple]:
    """Generate realistic, non-uniform sales order tuples across 12 months."""
    month_indices = list(range(len(MONTH_WINDOW)))
    month_weights = [m[2] for m in MONTH_WINDOW]

    rows: list[tuple] = []
    for _ in range(n_rows):
        m_idx = rng.choices(month_indices, weights=month_weights, k=1)[0]
        year, month, season_mult = MONTH_WINDOW[m_idx]
        order_date = _random_date_in_month(year, month, rng)

        region = rng.choices(REGIONS, weights=REGION_WEIGHTS, k=1)[0]
        category = rng.choices(CATEGORIES, weights=CATEGORY_WEIGHTS, k=1)[0]
        product_name, base_price, base_margin = rng.choice(CATEGORY_CATALOG[category])

        # Add distinct regional and category demand signal
        region_mult = {"North": 1.22, "West": 1.08, "South": 0.94, "East": 0.78}[region]
        units_sold = max(1, int(rng.gauss(14 * season_mult * region_mult, 4.5)))

        # Electronics gets an extra seasonal bump in Nov-Dec and dip in Jan-Feb
        if category == "Electronics" and month in (11, 12):
            units_sold = int(units_sold * 1.35)
        elif category == "Electronics" and month in (1, 2):
            units_sold = max(1, int(units_sold * 0.65))

        unit_price = base_price * rng.uniform(0.92, 1.08)
        revenue = round(units_sold * unit_price, 2)
        margin = max(0.10, min(0.65, base_margin + rng.uniform(-0.05, 0.05)))
        profit = round(revenue * margin, 2)

        # Keep faker seeded for deterministic auxiliary realistic metadata if extended
        _ = fake.random_int(min=100, max=999)

        rows.append(
            (order_date, region, category, product_name, units_sold, revenue, profit)
        )
    return rows


def generate_inventory_stock(n_rows: int, rng: random.Random) -> list[tuple]:
    """Generate inventory SKU records across 3 warehouses with below-reorder items."""
    rows: list[tuple] = []
    # Build deterministic pool of (warehouse, category, product) combinations
    warehouse_weights = [0.42, 0.34, 0.24]

    for idx in range(n_rows):
        warehouse = rng.choices(WAREHOUSES, weights=warehouse_weights, k=1)[0]
        category = CATEGORIES[idx % len(CATEGORIES)]
        base_product, base_price, _ = rng.choice(CATEGORY_CATALOG[category])
        product_name = f"{base_product} (SKU-{1000 + idx})"

        wh_mult = WAREHOUSE_STOCK_MULTIPLIER[warehouse]
        reorder_point = rng.randint(40, 110)

        # Intentionally place ~30% of SKUs below reorder_point for inventory risk charts
        is_low_stock = rng.random() < 0.30
        if is_low_stock:
            stock_level = max(2, int(reorder_point * rng.uniform(0.20, 0.85)))
        else:
            stock_level = int(reorder_point * rng.uniform(1.15, 3.20) * wh_mult)

        unit_cost = round(base_price * rng.uniform(0.48, 0.68), 2)
        rows.append(
            (warehouse, category, product_name, stock_level, reorder_point, unit_cost)
        )
    return rows


def generate_support_tickets(n_rows: int, rng: random.Random) -> list[tuple]:
    """Generate support ticket rows across 4 departments and 4 priority levels."""
    month_indices = list(range(len(MONTH_WINDOW)))
    rows: list[tuple] = []

    for _ in range(n_rows):
        year, month, _ = MONTH_WINDOW[rng.choice(month_indices)]
        created_date = _random_date_in_month(year, month, rng)
        department = rng.choices(DEPARTMENTS, weights=DEPT_WEIGHTS, k=1)[0]
        priority = rng.choices(PRIORITIES, weights=PRIORITY_WEIGHTS, k=1)[0]

        base_hours = DEPT_RESOLUTION_BASE[department]
        prio_mult = PRIORITY_RESOLUTION_MULT[priority]
        resolution_hours = round(
            max(0.5, rng.lognormvariate(0.0, 0.35) * base_hours * prio_mult),
            2,
        )

        # CSAT inversely correlates with resolution duration
        if resolution_hours <= 6:
            csat_score = rng.choices([3, 4, 5], weights=[0.10, 0.35, 0.55], k=1)[0]
        elif resolution_hours <= 16:
            csat_score = rng.choices([2, 3, 4, 5], weights=[0.12, 0.33, 0.38, 0.17], k=1)[0]
        else:
            csat_score = rng.choices([1, 2, 3, 4], weights=[0.28, 0.37, 0.25, 0.10], k=1)[0]

        rows.append(
            (created_date, department, priority, resolution_hours, csat_score)
        )
    return rows


def _get_table_counts() -> dict[str, int]:
    """Return current row counts for the 3 synthetic business tables."""
    counts: dict[str, int] = {}
    for table in ("sales_orders", "inventory_stock", "support_tickets"):
        result = execute_query(f"SELECT COUNT(*) FROM {table};", fetch=True)
        counts[table] = int(result[0][0]) if result else 0
    return counts


def seed_database(reset: bool = False, seed: int = 42) -> None:
    """Seed synthetic business data idempotently into PostgreSQL."""
    random.seed(seed)
    np.random.seed(seed)
    Faker.seed(seed)
    rng = random.Random(seed)
    fake = Faker()

    if reset:
        print("[seed_business_data] --reset specified: truncating business tables...")
        execute_query(
            "TRUNCATE TABLE sales_orders, inventory_stock, support_tickets RESTART IDENTITY;"
        )

    counts = _get_table_counts()
    if all(count > 0 for count in counts.values()):
        print(
            "[seed_business_data] Tables already populated "
            f"(sales_orders={counts['sales_orders']}, "
            f"inventory_stock={counts['inventory_stock']}, "
            f"support_tickets={counts['support_tickets']}). "
            "Skipping seed. Use --reset to re-seed."
        )
        return

    if counts["sales_orders"] == 0:
        sales_rows = generate_sales_orders(600, rng, fake)
        execute_batch_values(
            """
            INSERT INTO sales_orders
                (order_date, region, category, product_name, units_sold, revenue, profit)
            VALUES %s
            """,
            sales_rows,
        )
        print(f"[seed_business_data] Inserted {len(sales_rows)} rows into sales_orders.")
    else:
        print(f"[seed_business_data] sales_orders already has {counts['sales_orders']} rows; skipping.")

    if counts["inventory_stock"] == 0:
        inventory_rows = generate_inventory_stock(120, rng)
        execute_batch_values(
            """
            INSERT INTO inventory_stock
                (warehouse, category, product_name, stock_level, reorder_point, unit_cost)
            VALUES %s
            """,
            inventory_rows,
        )
        print(f"[seed_business_data] Inserted {len(inventory_rows)} rows into inventory_stock.")
    else:
        print(f"[seed_business_data] inventory_stock already has {counts['inventory_stock']} rows; skipping.")

    if counts["support_tickets"] == 0:
        ticket_rows = generate_support_tickets(400, rng)
        execute_batch_values(
            """
            INSERT INTO support_tickets
                (created_date, department, priority, resolution_hours, csat_score)
            VALUES %s
            """,
            ticket_rows,
        )
        print(f"[seed_business_data] Inserted {len(ticket_rows)} rows into support_tickets.")
    else:
        print(f"[seed_business_data] support_tickets already has {counts['support_tickets']} rows; skipping.")

    final_counts = _get_table_counts()
    print(f"[seed_business_data] Final row counts: {final_counts}")


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for data seeding."""
    parser = argparse.ArgumentParser(
        description="Seed synthetic Apex Retail Corp data into PostgreSQL."
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate business tables before seeding.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic data generation (default: 42).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    seed_database(reset=args.reset, seed=args.seed)
