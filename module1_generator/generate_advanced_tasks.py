"""Generate 18 additional medium and hard chart reasoning tasks."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import fetch_dataframe
from module1_generator.generate_tasks import (
    TaskSpec,
    _format_numeric,
    _format_question,
    _get_images_dir,
    _to_relative_posix,
    insert_tasks_idempotently,
    plot_bar_chart,
    plot_grouped_bar_chart,
    plot_line_chart,
)


def _records(df: pd.DataFrame, category_cols: list[str], value_cols: list[str]) -> list[dict]:
    """Convert chart source rows into JSON-safe task metadata."""
    rows = []
    for record in df[category_cols + value_cols].to_dict(orient="records"):
        rows.append({
            key: str(value) if key in category_cols else float(value)
            for key, value in record.items()
        })
    return rows


def _task(
    tasks: list[TaskSpec], images_dir: Path, *, domain: str, name: str,
    chart_type: str, difficulty: str, question: str, answer: str,
    verifier: str, query: str, labels: list[str], values: list[float],
    tolerance: float = 0.02, metadata: dict | None = None,
) -> None:
    image = images_dir / f"{domain}_{name}.png"
    detail = {"labels": labels, "values": values, "sql_query": query.strip(), "seed": 42}
    if metadata:
        detail.update(metadata)
    tasks.append(TaskSpec(
        domain=domain,
        chart_type=chart_type,
        difficulty=difficulty,
        image_path=_to_relative_posix(image),
        question=_format_question(question),
        ground_truth=answer,
        verifier_type=verifier,
        tolerance=tolerance,
        metadata_json=detail,
    ))


def build_sales(images: Path) -> list[TaskSpec]:
    tasks: list[TaskSpec] = []

    q = """SELECT TO_CHAR(order_date, 'YYYY-MM') AS period, SUM(revenue) AS revenue
           FROM sales_orders GROUP BY 1 ORDER BY 1"""
    df = fetch_dataframe(q)
    df["revenue"] = df["revenue"].astype(float)
    changes = df["revenue"].diff()
    idx = int(changes.idxmax())
    labels, values = df["period"].astype(str).tolist(), df["revenue"].tolist()
    plot_line_chart(labels, values, "Monthly Revenue", "Month", "Revenue ($)", images / "sales_revenue_mom_medium_003.png")
    _task(tasks, images, domain="sales", name="revenue_mom_medium_003", chart_type="line", difficulty="medium",
          question="Across the chart, which month had the largest positive month-over-month increase in total revenue? Give the month as YYYY-MM.",
          answer=labels[idx], verifier="exact", query=q, labels=labels, values=values)

    q = """SELECT region, category, SUM(revenue) AS revenue FROM sales_orders
           GROUP BY region, category ORDER BY region, category"""
    df = fetch_dataframe(q)
    df["revenue"] = df["revenue"].astype(float)
    piv = df.pivot(index="region", columns="category", values="revenue").fillna(0)
    answer = str((piv["Electronics"] - piv["Furniture"]).abs().idxmin())
    plot_grouped_bar_chart(df, "region", "category", "revenue", "Revenue by Region and Category", "Region", "Revenue ($)", images / "sales_region_category_medium_003.png")
    _task(tasks, images, domain="sales", name="region_category_medium_003", chart_type="grouped_bar", difficulty="medium",
          question="In which region are Electronics and Furniture revenues closest to each other?", answer=answer,
          verifier="exact", query=q, labels=piv.index.astype(str).tolist(), values=piv.to_numpy().tolist(),
          metadata={"rows": _records(df, ["region", "category"], ["revenue"])})

    q = """SELECT TO_CHAR(order_date, 'YYYY-MM') AS period,
                  SUM(revenue) AS revenue, SUM(profit) AS profit
           FROM sales_orders GROUP BY 1 ORDER BY 1"""
    df = fetch_dataframe(q)
    df[["revenue", "profit"]] = df[["revenue", "profit"]].astype(float)
    chart = df.melt(id_vars="period", value_vars=["revenue", "profit"], var_name="metric", value_name="amount")
    answer = str(df.loc[df["profit"].idxmax(), "period"])
    plot_grouped_bar_chart(chart, "period", "metric", "amount", "Monthly Revenue and Profit", "Month", "Amount ($)", images / "sales_margin_medium_003.png")
    _task(tasks, images, domain="sales", name="margin_medium_003", chart_type="grouped_bar", difficulty="medium",
          question="Which month had the highest total profit? Give the month as YYYY-MM.",
          answer=answer, verifier="exact", query=q, labels=df["period"].astype(str).tolist(),
          values=chart["amount"].astype(float).tolist(), metadata={"rows": _records(chart, ["period", "metric"], ["amount"])})

    q = """SELECT region, category, SUM(revenue) AS revenue FROM sales_orders
           GROUP BY region, category ORDER BY region, category"""
    df = fetch_dataframe(q)
    df["revenue"] = df["revenue"].astype(float)
    spread = df.groupby("region")["revenue"].agg(lambda s: s.max() - s.min())
    answer = str(spread.idxmax())
    piv = df.pivot(index="region", columns="category", values="revenue").fillna(0)
    plot_grouped_bar_chart(df, "region", "category", "revenue", "Revenue Range by Region", "Region", "Revenue ($)", images / "sales_revenue_spread_hard_003.png")
    _task(tasks, images, domain="sales", name="revenue_spread_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="For which region is the gap between its highest-revenue and lowest-revenue product categories largest?", answer=answer,
          verifier="exact", query=q, labels=piv.index.astype(str).tolist(), values=piv.to_numpy().tolist(),
          metadata={"rows": _records(df, ["region", "category"], ["revenue"])})

    q = """SELECT TO_CHAR(order_date, 'YYYY-MM') AS period, SUM(revenue) AS revenue
           FROM sales_orders GROUP BY 1 ORDER BY 1"""
    df = fetch_dataframe(q)
    df["revenue"] = df["revenue"].astype(float)
    q4_total = df.loc[df["period"].isin(["2025-10", "2025-11", "2025-12"]), "revenue"].sum()
    year_total = df.loc[df["period"].str.startswith("2025"), "revenue"].sum()
    answer = _format_numeric(100 * q4_total / year_total, 1)
    labels, values = df["period"].astype(str).tolist(), df["revenue"].tolist()
    plot_bar_chart(labels, values, "Monthly Revenue in 2025-2026", "Month", "Revenue ($)", images / "sales_q4_share_hard_003.png", hard_mode=True)
    _task(tasks, images, domain="sales", name="q4_share_hard_003", chart_type="bar", difficulty="hard",
          question="What percentage of the company's 2025 revenue was generated in October through December 2025? Give a numeric percentage.",
          answer=answer, verifier="numeric", query=q, labels=labels, values=values, tolerance=0.05)

    q = """SELECT category, SUM(revenue) AS revenue, SUM(profit) AS profit
           FROM sales_orders GROUP BY category ORDER BY category"""
    df = fetch_dataframe(q)
    df[["revenue", "profit"]] = df[["revenue", "profit"]].astype(float)
    answer = str((df.set_index("category")["profit"] / df.set_index("category")["revenue"]).idxmin())
    chart = df.melt(id_vars="category", value_vars=["revenue", "profit"], var_name="metric", value_name="amount")
    plot_grouped_bar_chart(chart, "category", "metric", "amount", "Revenue and Profit by Category", "Category", "Amount ($)", images / "sales_category_margin_hard_003.png")
    _task(tasks, images, domain="sales", name="category_margin_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="Which product category has the lowest profit margin, calculated as total profit divided by total revenue?", answer=answer,
          verifier="exact", query=q, labels=df["category"].astype(str).tolist(), values=chart["amount"].astype(float).tolist(),
          metadata={"rows": _records(chart, ["category", "metric"], ["amount"])})
    return tasks


def build_inventory(images: Path) -> list[TaskSpec]:
    tasks: list[TaskSpec] = []

    q = """SELECT category, SUM(stock_level) AS stock, SUM(reorder_point) AS reorder
           FROM inventory_stock GROUP BY category ORDER BY category"""
    df = fetch_dataframe(q)
    df[["stock", "reorder"]] = df[["stock", "reorder"]].astype(float)
    chart = df.melt(id_vars="category", value_vars=["stock", "reorder"], var_name="measure", value_name="units")
    answer = str((df.set_index("category")["stock"] - df.set_index("category")["reorder"]).idxmax())
    plot_grouped_bar_chart(chart, "category", "measure", "units", "Stock and Reorder Point by Category", "Category", "Units", images / "inventory_surplus_medium_003.png")
    _task(tasks, images, domain="inventory", name="surplus_medium_003", chart_type="grouped_bar", difficulty="medium",
          question="Which product category has the largest surplus of stock over its reorder point when all warehouses are combined?", answer=answer,
          verifier="exact", query=q, labels=df["category"].astype(str).tolist(), values=chart["units"].astype(float).tolist(),
          metadata={"rows": _records(chart, ["category", "measure"], ["units"])})

    q = """SELECT category, SUM(stock_level * unit_cost) AS inventory_value
           FROM inventory_stock GROUP BY category ORDER BY category"""
    df = fetch_dataframe(q)
    df["inventory_value"] = df["inventory_value"].astype(float)
    order = df.sort_values("inventory_value", ascending=False)
    answer = str(order.iloc[1]["category"])
    labels, values = df["category"].astype(str).tolist(), df["inventory_value"].tolist()
    plot_bar_chart(labels, values, "Inventory Value by Category", "Category", "Inventory Value ($)", images / "inventory_rank_medium_003.png")
    _task(tasks, images, domain="inventory", name="rank_medium_003", chart_type="bar", difficulty="medium",
          question="Which product category has the second-highest total inventory value across all warehouses?", answer=answer,
          verifier="exact", query=q, labels=labels, values=values)

    q = """SELECT warehouse, category, SUM(stock_level) AS stock
           FROM inventory_stock GROUP BY warehouse, category ORDER BY warehouse, category"""
    df = fetch_dataframe(q)
    df["stock"] = df["stock"].astype(float)
    answer = str(df.groupby("category")["stock"].sum().idxmin())
    piv = df.pivot(index="warehouse", columns="category", values="stock").fillna(0)
    plot_grouped_bar_chart(df, "warehouse", "category", "stock", "Stock by Warehouse and Category", "Warehouse", "Stock Units", images / "inventory_category_total_medium_003.png")
    _task(tasks, images, domain="inventory", name="category_total_medium_003", chart_type="grouped_bar", difficulty="medium",
          question="Which category has the lowest combined stock across all three warehouses?", answer=answer,
          verifier="exact", query=q, labels=piv.index.astype(str).tolist(), values=piv.to_numpy().tolist(),
          metadata={"rows": _records(df, ["warehouse", "category"], ["stock"])})

    q = """SELECT warehouse, COUNT(*) AS sku_count,
                  COUNT(*) FILTER (WHERE stock_level < reorder_point) AS below_reorder
           FROM inventory_stock GROUP BY warehouse ORDER BY warehouse"""
    df = fetch_dataframe(q)
    df[["sku_count", "below_reorder"]] = df[["sku_count", "below_reorder"]].astype(float)
    answer = _format_numeric(100 * df["below_reorder"].sum() / df["sku_count"].sum(), 1)
    chart = df.melt(id_vars="warehouse", value_vars=["sku_count", "below_reorder"], var_name="measure", value_name="skus")
    plot_grouped_bar_chart(chart, "warehouse", "measure", "skus", "Low-Stock SKUs by Warehouse", "Warehouse", "SKU Count", images / "inventory_low_stock_hard_003.png")
    _task(tasks, images, domain="inventory", name="low_stock_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="Across all warehouses combined, what percentage of SKUs are below their reorder point? Give a numeric percentage.", answer=answer,
          verifier="numeric", query=q, labels=df["warehouse"].astype(str).tolist(), values=chart["skus"].astype(float).tolist(), tolerance=0.05,
          metadata={"rows": _records(chart, ["warehouse", "measure"], ["skus"])})

    q = """SELECT warehouse, category, SUM(stock_level * unit_cost) AS value
           FROM inventory_stock GROUP BY warehouse, category ORDER BY warehouse, category"""
    df = fetch_dataframe(q)
    df["value"] = df["value"].astype(float)
    answer = str(df.groupby("warehouse")["value"].sum().idxmax())
    piv = df.pivot(index="warehouse", columns="category", values="value").fillna(0)
    plot_grouped_bar_chart(df, "warehouse", "category", "value", "Inventory Value by Warehouse and Category", "Warehouse", "Inventory Value ($)", images / "inventory_warehouse_value_hard_003.png")
    _task(tasks, images, domain="inventory", name="warehouse_value_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="Which warehouse holds the greatest total inventory value after adding the values of all its product categories?", answer=answer,
          verifier="exact", query=q, labels=piv.index.astype(str).tolist(), values=piv.to_numpy().tolist(),
          metadata={"rows": _records(df, ["warehouse", "category"], ["value"])})

    q = """SELECT category, SUM(stock_level) AS stock, SUM(reorder_point) AS reorder
           FROM inventory_stock GROUP BY category ORDER BY category"""
    df = fetch_dataframe(q)
    answer = str((df.assign(surplus=df["stock"] - df["reorder"]).set_index("category")["surplus"]).idxmin())
    chart = df.melt(id_vars="category", value_vars=["stock", "reorder"], var_name="measure", value_name="units")
    plot_grouped_bar_chart(chart, "category", "measure", "units", "Combined Stock vs Reorder by Category", "Category", "Units", images / "inventory_below_categories_hard_003.png")
    _task(tasks, images, domain="inventory", name="below_categories_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="Which product category has the smallest gap between its combined stock and combined reorder point across all warehouses?",
          answer=answer, verifier="exact", query=q, labels=df["category"].astype(str).tolist(), values=chart["units"].astype(float).tolist(),
          metadata={"rows": _records(chart, ["category", "measure"], ["units"])})
    return tasks


def build_support(images: Path) -> list[TaskSpec]:
    tasks: list[TaskSpec] = []

    q = """SELECT TO_CHAR(created_date, 'YYYY-MM') AS period, COUNT(*) AS tickets
           FROM support_tickets GROUP BY 1 ORDER BY 1"""
    df = fetch_dataframe(q)
    df["tickets"] = df["tickets"].astype(float)
    labels, values = df["period"].astype(str).tolist(), df["tickets"].tolist()
    answer = labels[int(df["tickets"].idxmax())]
    plot_line_chart(labels, values, "Monthly Support Ticket Volume", "Month", "Tickets", images / "support_peak_month_medium_003.png")
    _task(tasks, images, domain="support", name="peak_month_medium_003", chart_type="line", difficulty="medium",
          question="Which month had the highest number of support tickets? Give the month as YYYY-MM.", answer=answer,
          verifier="exact", query=q, labels=labels, values=values)

    q = """SELECT department, priority, AVG(resolution_hours) AS avg_hours
           FROM support_tickets GROUP BY department, priority ORDER BY department, priority"""
    df = fetch_dataframe(q)
    df["avg_hours"] = df["avg_hours"].astype(float)
    answer = str(df[df["priority"] == "Critical"].sort_values("avg_hours").iloc[0]["department"])
    plot_grouped_bar_chart(df, "department", "priority", "avg_hours", "Average Resolution Hours by Department and Priority", "Department", "Average Hours", images / "support_critical_speed_medium_003.png")
    _task(tasks, images, domain="support", name="critical_speed_medium_003", chart_type="grouped_bar", difficulty="medium",
          question="Which department resolves Critical-priority tickets in the fewest average hours?", answer=answer,
          verifier="exact", query=q, labels=sorted(df["department"].astype(str).unique().tolist()), values=df["avg_hours"].tolist(),
          metadata={"rows": _records(df, ["department", "priority"], ["avg_hours"])})

    q = "SELECT department, AVG(csat_score) AS avg_csat FROM support_tickets GROUP BY department ORDER BY department"
    df = fetch_dataframe(q)
    df["avg_csat"] = df["avg_csat"].astype(float)
    labels, values = df["department"].astype(str).tolist(), df["avg_csat"].tolist()
    plot_bar_chart(labels, values, "Average Customer Satisfaction by Department", "Department", "Average CSAT (1-5)", images / "support_csat_medium_003.png")
    _task(tasks, images, domain="support", name="csat_medium_003", chart_type="bar", difficulty="medium",
          question="Which support department has the highest average customer satisfaction score?", answer=labels[int(df["avg_csat"].idxmax())],
          verifier="exact", query=q, labels=labels, values=values)

    q = """SELECT department, priority, COUNT(*) AS tickets
           FROM support_tickets GROUP BY department, priority ORDER BY department, priority"""
    df = fetch_dataframe(q)
    df["tickets"] = df["tickets"].astype(float)
    critical = df[df["priority"] == "Critical"]
    answer = _format_numeric(100 * critical.loc[critical["department"] == "Technical", "tickets"].sum() / critical["tickets"].sum(), 1)
    plot_grouped_bar_chart(df, "department", "priority", "tickets", "Ticket Volume by Department and Priority", "Department", "Ticket Count", images / "support_critical_share_hard_003.png")
    _task(tasks, images, domain="support", name="critical_share_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="What percentage of all Critical-priority tickets came from the Technical department? Give a numeric percentage.", answer=answer,
          verifier="numeric", query=q, labels=sorted(df["department"].astype(str).unique().tolist()), values=df["tickets"].tolist(), tolerance=0.05,
          metadata={"rows": _records(df, ["department", "priority"], ["tickets"])})

    q = """SELECT TO_CHAR(created_date, 'YYYY-MM') AS period, AVG(resolution_hours) AS avg_hours
           FROM support_tickets GROUP BY 1 ORDER BY 1"""
    df = fetch_dataframe(q)
    df["avg_hours"] = df["avg_hours"].astype(float)
    pairs = [(df.loc[i, "avg_hours"] + df.loc[i + 1, "avg_hours"], i) for i in range(len(df) - 1)]
    _, idx = max(pairs)
    labels, values = df["period"].astype(str).tolist(), df["avg_hours"].tolist()
    answer = f"{labels[idx]} and {labels[idx + 1]}"
    plot_line_chart(labels, values, "Monthly Average Resolution Time", "Month", "Average Hours", images / "support_two_month_peak_hard_003.png", hard_mode=True)
    _task(tasks, images, domain="support", name="two_month_peak_hard_003", chart_type="line", difficulty="hard",
          question="Which consecutive two-month period has the largest sum of the two monthly average resolution times? Answer with both months as YYYY-MM and YYYY-MM.", answer=answer,
          verifier="exact", query=q, labels=labels, values=values)

    q = """SELECT department, priority, AVG(resolution_hours) AS avg_hours
           FROM support_tickets WHERE priority IN ('High', 'Low')
           GROUP BY department, priority ORDER BY department, priority"""
    df = fetch_dataframe(q)
    df["avg_hours"] = df["avg_hours"].astype(float)
    piv = df.pivot(index="department", columns="priority", values="avg_hours")
    answer = str((piv["Low"] - piv["High"]).idxmax())
    plot_grouped_bar_chart(df, "department", "priority", "avg_hours", "High vs Low Priority Resolution Time", "Department", "Average Hours", images / "support_priority_gap_hard_003.png")
    _task(tasks, images, domain="support", name="priority_gap_hard_003", chart_type="grouped_bar", difficulty="hard",
          question="Which department has the largest gap between its average Low-priority and High-priority resolution times?", answer=answer,
          verifier="exact", query=q, labels=piv.index.astype(str).tolist(), values=df["avg_hours"].tolist(),
          metadata={"rows": _records(df, ["department", "priority"], ["avg_hours"])})
    return tasks


def main() -> None:
    images = _get_images_dir()
    tasks = build_sales(images) + build_inventory(images) + build_support(images)
    print(f"Generated {len(tasks)} additional chart tasks; inserting idempotently.")
    inserted = insert_tasks_idempotently(tasks)
    print(f"Inserted {inserted}; {len(tasks) - inserted} already existed.")


if __name__ == "__main__":
    main()
