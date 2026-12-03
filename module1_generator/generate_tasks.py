"""Programmatically generate visual chart tasks and deterministic ground truth from PostgreSQL."""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import matplotlib

matplotlib.use("Agg")  # Non-interactive backend for headless chart rendering

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
import seaborn as sns
from dotenv import load_dotenv

# Ensure project root is importable when executed directly as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import execute_query, fetch_dataframe  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

PROMPT_SUFFIX = (
    'Respond ONLY with valid JSON in this exact format without any extra text: '
    '{"answer": "<your_answer>"}'
)
DPI = 150


@dataclass
class TaskSpec:
    """Container for a generated visual task prior to DB insertion."""

    domain: str
    chart_type: str
    difficulty: str
    image_path: str
    question: str
    ground_truth: str
    verifier_type: str
    tolerance: float
    metadata_json: dict[str, Any]


def _format_question(prompt_body: str) -> str:
    """Append the mandatory strict-JSON instruction to a task question."""
    return f"{prompt_body.strip()} {PROMPT_SUFFIX}"


def _format_numeric(value: float, decimals: int = 2) -> str:
    """Format numeric ground truth cleanly without currency symbols or commas."""
    if decimals == 0:
        return str(int(round(value)))
    return f"{value:.{decimals}f}"


def _get_images_dir() -> Path:
    """Resolve the output image directory from IMAGES_DIR env var or default."""
    rel = os.getenv("IMAGES_DIR", "dataset/images")
    path = Path(rel)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def _to_relative_posix(path: Path) -> str:
    """Return project-relative POSIX path string for database portability."""
    try:
        return path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _format_axis_tick(val: float, _pos: int) -> str:
    """Format y-axis ticks cleanly without truncating fractional hours/rates."""
    if abs(val) >= 100 or float(val).is_integer():
        return f"{val:,.0f}"
    return f"{val:,.1f}"


def _apply_clean_y_formatter(ax: plt.Axes) -> None:
    """Apply clean numeric formatting to the y-axis."""
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(_format_axis_tick))


def _save_figure(fig: plt.Figure, output_path: Path) -> None:
    """Save figure at 150 DPI with tight layout and close it cleanly."""
    fig.tight_layout()
    fig.savefig(output_path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Reusable Chart Plotting Helpers
# ---------------------------------------------------------------------------

def plot_bar_chart(
    labels: list[str],
    values: list[float],
    title: str,
    xlabel: str,
    ylabel: str,
    output_path: Path,
    *,
    hard_mode: bool = False,
    monochrome_palette: str = "Blues_r",
    value_format: str = "{:,.0f}",
) -> None:
    """Render either an Easy bar chart (gridlines + labels) or Hard stress-test bar chart."""
    sns.set_theme(style="whitegrid" if not hard_mode else "white")
    fig, ax = plt.subplots(figsize=(9, 5.5))

    if hard_mode:
        palette = sns.color_palette(monochrome_palette, n_colors=len(labels))
    else:
        palette = sns.color_palette("Set2", n_colors=len(labels))

    bars = ax.bar(labels, values, color=palette, edgecolor="#222222", linewidth=0.8)
    ax.set_title(title, fontsize=13, fontweight="bold", pad=14)
    ax.set_xlabel(xlabel, fontsize=11, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=11, labelpad=8)

    if hard_mode:
        ax.grid(False)
        ax.yaxis.set_major_locator(mticker.MaxNLocator(nbins=8))
        ax.yaxis.set_minor_locator(mticker.AutoMinorLocator(2))
        ax.tick_params(axis="y", which="minor", length=4)
    else:
        ax.grid(axis="y", linestyle="--", alpha=0.6)
        ax.grid(axis="x", visible=False)
        max_val = max(values) if values else 1
        for bar, val in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + max_val * 0.015,
                value_format.format(val),
                ha="center",
                va="bottom",
                fontsize=9.5,
                fontweight="semibold",
            )
        ax.set_ylim(0, max_val * 1.14)

    _apply_clean_y_formatter(ax)
    sns.despine(ax=ax)
    _save_figure(fig, output_path)


def plot_pie_chart(
    labels: list[str],
    values: list[float],
    title: str,
    output_path: Path,
) -> None:
    """Render a clean Easy pie chart with distinct colors and percentage labels."""
    sns.set_theme(style="white")
    fig, ax = plt.subplots(figsize=(8, 6))
    colors = sns.color_palette("tab10", n_colors=len(labels))

    wedges, texts, autotexts = ax.pie(
        values,
        labels=labels,
        autopct="%1.1f%%",
        startangle=140,
        colors=colors,
        pctdistance=0.75,
        wedgeprops={"edgecolor": "white", "linewidth": 1.5},
    )
    for txt in texts:
        txt.set_fontsize(10.5)
        txt.set_fontweight("semibold")
    for autotxt in autotexts:
        autotxt.set_fontsize(9.5)
        autotxt.set_color("white")
        autotxt.set_fontweight("bold")

    ax.set_title(title, fontsize=13, fontweight="bold", pad=16)
    ax.axis("equal")
    _save_figure(fig, output_path)


def plot_line_chart(
    labels: list[str],
    values: list[float],
    title: str,
    xlabel: str,
    ylabel: str,
    output_path: Path,
    *,
    hard_mode: bool = False,
) -> None:
    """Render a Medium or Hard monthly trend line chart with rotated x-axis labels."""
    sns.set_theme(style="whitegrid" if not hard_mode else "white")
    fig, ax = plt.subplots(figsize=(10, 5.5))

    line_color = "#1f77b4" if not hard_mode else "#333333"
    ax.plot(
        labels,
        values,
        marker="o",
        linewidth=2.4,
        markersize=6.5,
        color=line_color,
    )
    ax.set_title(title, fontsize=13, fontweight="bold", pad=14)
    ax.set_xlabel(xlabel, fontsize=11, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=11, labelpad=8)
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right")

    if hard_mode:
        ax.grid(False)
        ax.yaxis.set_major_locator(mticker.MaxNLocator(nbins=8))
    else:
        ax.grid(True, linestyle="--", alpha=0.55)

    _apply_clean_y_formatter(ax)
    sns.despine(ax=ax)
    _save_figure(fig, output_path)


def plot_grouped_bar_chart(
    df: pd.DataFrame,
    x_col: str,
    hue_col: str,
    y_col: str,
    title: str,
    xlabel: str,
    ylabel: str,
    output_path: Path,
) -> None:
    """Render a Medium grouped bar chart with rotated x-axis labels and legend."""
    sns.set_theme(style="whitegrid")
    fig, ax = plt.subplots(figsize=(10, 5.8))

    sns.barplot(
        data=df,
        x=x_col,
        y=y_col,
        hue=hue_col,
        palette="viridis",
        edgecolor="#222222",
        linewidth=0.7,
        ax=ax,
    )
    ax.set_title(title, fontsize=13, fontweight="bold", pad=14)
    ax.set_xlabel(xlabel, fontsize=11, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=11, labelpad=8)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.legend(title=hue_col.replace("_", " ").title(), frameon=True)
    _apply_clean_y_formatter(ax)
    sns.despine(ax=ax)
    _save_figure(fig, output_path)


# ---------------------------------------------------------------------------
# Task Builders (6 per domain = 18 diverse tasks)
# ---------------------------------------------------------------------------

def build_sales_tasks(images_dir: Path, seed: int) -> list[TaskSpec]:
    """Generate 6 visual tasks for the sales domain (2 Easy, 2 Medium, 2 Hard)."""
    tasks: list[TaskSpec] = []

    # 1. Easy (Bar, exact): Highest revenue region
    q1 = """
        SELECT region, ROUND(SUM(revenue), 2) AS total_revenue
        FROM sales_orders
        GROUP BY region
        ORDER BY total_revenue DESC;
    """
    df1 = fetch_dataframe(q1)
    df1["total_revenue"] = df1["total_revenue"].astype(float)
    labels1 = df1["region"].tolist()
    values1 = df1["total_revenue"].tolist()
    gt1 = str(df1.loc[df1["total_revenue"].idxmax(), "region"])
    out1 = images_dir / "sales_bar_easy_001.png"
    plot_bar_chart(
        labels1,
        values1,
        title="Apex Retail Corp — Total Revenue by Region",
        xlabel="Region",
        ylabel="Total Revenue ($)",
        output_path=out1,
        value_format="${:,.0f}",
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="bar",
            difficulty="easy",
            image_path=_to_relative_posix(out1),
            question=_format_question("Which region generated the highest total revenue?"),
            ground_truth=gt1,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels1, "values": values1, "sql_query": q1.strip(), "seed": seed},
        )
    )

    # 2. Easy (Pie, exact): Smallest units sold category
    q2 = """
        SELECT category, SUM(units_sold) AS total_units
        FROM sales_orders
        GROUP BY category
        ORDER BY total_units DESC;
    """
    df2 = fetch_dataframe(q2)
    df2["total_units"] = df2["total_units"].astype(int)
    labels2 = df2["category"].tolist()
    values2 = df2["total_units"].tolist()
    gt2 = str(df2.loc[df2["total_units"].idxmin(), "category"])
    out2 = images_dir / "sales_pie_easy_002.png"
    plot_pie_chart(
        labels2,
        values2,
        title="Apex Retail Corp — Share of Units Sold by Category",
        output_path=out2,
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="pie",
            difficulty="easy",
            image_path=_to_relative_posix(out2),
            question=_format_question(
                "Which product category accounted for the smallest share of total units sold?"
            ),
            ground_truth=gt2,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels2, "values": values2, "sql_query": q2.strip(), "seed": seed},
        )
    )

    # 3. Medium (Line, exact): Month with lowest Electronics revenue
    q3 = """
        SELECT TO_CHAR(order_date, 'YYYY-MM') AS month,
               ROUND(SUM(revenue), 2) AS monthly_revenue
        FROM sales_orders
        WHERE category = 'Electronics'
        GROUP BY month
        ORDER BY month ASC;
    """
    df3 = fetch_dataframe(q3)
    df3["monthly_revenue"] = df3["monthly_revenue"].astype(float)
    labels3 = df3["month"].tolist()
    values3 = df3["monthly_revenue"].tolist()
    gt3 = str(df3.loc[df3["monthly_revenue"].idxmin(), "month"])
    out3 = images_dir / "sales_line_medium_001.png"
    plot_line_chart(
        labels3,
        values3,
        title="Monthly Electronics Revenue Trend (2025–2026)",
        xlabel="Month (YYYY-MM)",
        ylabel="Revenue ($)",
        output_path=out3,
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="line",
            difficulty="medium",
            image_path=_to_relative_posix(out3),
            question=_format_question(
                "In which month (YYYY-MM) did Electronics reach its lowest revenue?"
            ),
            ground_truth=gt3,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels3, "values": values3, "sql_query": q3.strip(), "seed": seed},
        )
    )

    # 4. Medium (Grouped Bar, boolean): Electronics vs Furniture profit across all regions
    q4 = """
        SELECT region, category, ROUND(SUM(profit), 2) AS total_profit
        FROM sales_orders
        WHERE category IN ('Electronics', 'Furniture')
        GROUP BY region, category
        ORDER BY region, category;
    """
    df4 = fetch_dataframe(q4)
    df4["total_profit"] = df4["total_profit"].astype(float)
    piv4 = df4.pivot(index="region", columns="category", values="total_profit").fillna(0.0)
    all_higher = bool((piv4["Electronics"] > piv4["Furniture"]).all())
    gt4 = "true" if all_higher else "false"
    out4 = images_dir / "sales_grouped_bar_medium_002.png"
    plot_grouped_bar_chart(
        df4,
        x_col="region",
        hue_col="category",
        y_col="total_profit",
        title="Total Profit by Region: Electronics vs Furniture",
        xlabel="Region",
        ylabel="Total Profit ($)",
        output_path=out4,
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="grouped_bar",
            difficulty="medium",
            image_path=_to_relative_posix(out4),
            question=_format_question(
                "Did Electronics generate higher total profit than Furniture in every region? "
                "Answer true or false."
            ),
            ground_truth=gt4,
            verifier_type="boolean",
            tolerance=0.02,
            metadata_json={
                "labels": piv4.index.tolist(),
                "values": piv4.to_dict(orient="index"),
                "sql_query": q4.strip(),
                "seed": seed,
            },
        )
    )

    # 5. Hard (Bar, numeric): Difference between highest and second-highest category revenue
    q5 = """
        SELECT category, ROUND(SUM(revenue), 2) AS total_revenue
        FROM sales_orders
        GROUP BY category
        ORDER BY total_revenue DESC;
    """
    df5 = fetch_dataframe(q5)
    df5["total_revenue"] = df5["total_revenue"].astype(float)
    labels5 = df5["category"].tolist()
    values5 = df5["total_revenue"].tolist()
    sorted_vals5 = sorted(values5, reverse=True)
    gt5 = _format_numeric(sorted_vals5[0] - sorted_vals5[1], decimals=2)
    out5 = images_dir / "sales_bar_hard_001.png"
    plot_bar_chart(
        labels5,
        values5,
        title="Total Revenue by Product Category",
        xlabel="Category",
        ylabel="Total Revenue ($)",
        output_path=out5,
        hard_mode=True,
        monochrome_palette="Blues_r",
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="bar",
            difficulty="hard",
            image_path=_to_relative_posix(out5),
            question=_format_question(
                "What is the approximate difference in total revenue between the highest "
                "and second-highest category? Provide a numeric value without currency symbols."
            ),
            ground_truth=gt5,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels5, "values": values5, "sql_query": q5.strip(), "seed": seed},
        )
    )

    # 6. Hard (Line, numeric): Sum of profit for 2025-11 and 2025-12
    q6 = """
        SELECT TO_CHAR(order_date, 'YYYY-MM') AS month,
               ROUND(SUM(profit), 2) AS total_profit
        FROM sales_orders
        GROUP BY month
        ORDER BY month ASC;
    """
    df6 = fetch_dataframe(q6)
    df6["total_profit"] = df6["total_profit"].astype(float)
    labels6 = df6["month"].tolist()
    values6 = df6["total_profit"].tolist()
    nov_dec_sum = float(df6.loc[df6["month"].isin(["2025-11", "2025-12"]), "total_profit"].sum())
    gt6 = _format_numeric(nov_dec_sum, decimals=2)
    out6 = images_dir / "sales_line_hard_002.png"
    plot_line_chart(
        labels6,
        values6,
        title="Company-Wide Monthly Profit (2025–2026)",
        xlabel="Month (YYYY-MM)",
        ylabel="Total Profit ($)",
        output_path=out6,
        hard_mode=True,
    )
    tasks.append(
        TaskSpec(
            domain="sales",
            chart_type="line",
            difficulty="hard",
            image_path=_to_relative_posix(out6),
            question=_format_question(
                "What is the combined sum of total profit for 2025-11 and 2025-12? "
                "Provide a numeric value without currency symbols."
            ),
            ground_truth=gt6,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels6, "values": values6, "sql_query": q6.strip(), "seed": seed},
        )
    )

    return tasks


def build_inventory_tasks(images_dir: Path, seed: int) -> list[TaskSpec]:
    """Generate 6 visual tasks for the inventory domain (2 Easy, 2 Medium, 2 Hard)."""
    tasks: list[TaskSpec] = []

    # 7. Easy (Bar, exact): Warehouse with most total stock
    q1 = """
        SELECT warehouse, SUM(stock_level) AS total_stock
        FROM inventory_stock
        GROUP BY warehouse
        ORDER BY total_stock DESC;
    """
    df1 = fetch_dataframe(q1)
    df1["total_stock"] = df1["total_stock"].astype(int)
    labels1 = df1["warehouse"].tolist()
    values1 = df1["total_stock"].tolist()
    gt1 = str(df1.loc[df1["total_stock"].idxmax(), "warehouse"])
    out1 = images_dir / "inventory_bar_easy_001.png"
    plot_bar_chart(
        labels1,
        values1,
        title="Total Stock Units by Warehouse",
        xlabel="Warehouse",
        ylabel="Total Stock Units",
        output_path=out1,
        value_format="{:,.0f}",
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="bar",
            difficulty="easy",
            image_path=_to_relative_posix(out1),
            question=_format_question("Which warehouse holds the most total stock?"),
            ground_truth=gt1,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels1, "values": values1, "sql_query": q1.strip(), "seed": seed},
        )
    )

    # 8. Easy (Pie, exact): Category with largest share of low-stock SKUs
    q2 = """
        SELECT category, COUNT(*) AS low_stock_skus
        FROM inventory_stock
        WHERE stock_level < reorder_point
        GROUP BY category
        ORDER BY low_stock_skus DESC;
    """
    df2 = fetch_dataframe(q2)
    df2["low_stock_skus"] = df2["low_stock_skus"].astype(int)
    labels2 = df2["category"].tolist()
    values2 = df2["low_stock_skus"].tolist()
    gt2 = str(df2.loc[df2["low_stock_skus"].idxmax(), "category"])
    out2 = images_dir / "inventory_pie_easy_002.png"
    plot_pie_chart(
        labels2,
        values2,
        title="SKUs Below Reorder Point by Category",
        output_path=out2,
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="pie",
            difficulty="easy",
            image_path=_to_relative_posix(out2),
            question=_format_question(
                "Which category accounts for the largest share of SKUs below their reorder point?"
            ),
            ground_truth=gt2,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels2, "values": values2, "sql_query": q2.strip(), "seed": seed},
        )
    )

    # 9. Medium (Grouped Bar, exact): Highest stock category inside WH-Alpha
    q3 = """
        SELECT category, warehouse, SUM(stock_level) AS total_stock
        FROM inventory_stock
        GROUP BY category, warehouse
        ORDER BY category, warehouse;
    """
    df3 = fetch_dataframe(q3)
    df3["total_stock"] = df3["total_stock"].astype(int)
    alpha_df = df3[df3["warehouse"] == "WH-Alpha"]
    gt3 = str(alpha_df.loc[alpha_df["total_stock"].idxmax(), "category"])
    piv3 = df3.pivot(index="category", columns="warehouse", values="total_stock").fillna(0)
    out3 = images_dir / "inventory_grouped_bar_medium_001.png"
    plot_grouped_bar_chart(
        df3,
        x_col="category",
        hue_col="warehouse",
        y_col="total_stock",
        title="Total Stock Level by Category and Warehouse",
        xlabel="Category",
        ylabel="Total Stock Units",
        output_path=out3,
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="grouped_bar",
            difficulty="medium",
            image_path=_to_relative_posix(out3),
            question=_format_question(
                "Which category has the highest total stock level in WH-Alpha?"
            ),
            ground_truth=gt3,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={
                "labels": piv3.index.tolist(),
                "values": piv3.to_dict(orient="index"),
                "sql_query": q3.strip(),
                "seed": seed,
            },
        )
    )

    # 10. Medium (Grouped Bar, boolean): WH-Gamma avg stock > 2x avg reorder point
    q4 = """
        SELECT warehouse,
               ROUND(AVG(stock_level), 2) AS avg_stock_level,
               ROUND(AVG(reorder_point), 2) AS avg_reorder_point
        FROM inventory_stock
        GROUP BY warehouse
        ORDER BY warehouse;
    """
    df4 = fetch_dataframe(q4)
    df4["avg_stock_level"] = df4["avg_stock_level"].astype(float)
    df4["avg_reorder_point"] = df4["avg_reorder_point"].astype(float)
    gamma_row = df4.loc[df4["warehouse"] == "WH-Gamma"].iloc[0]
    gt4 = "true" if gamma_row["avg_stock_level"] > 2.0 * gamma_row["avg_reorder_point"] else "false"
    melted4 = df4.melt(
        id_vars="warehouse",
        value_vars=["avg_stock_level", "avg_reorder_point"],
        var_name="metric",
        value_name="units",
    )
    melted4["metric"] = melted4["metric"].replace(
        {"avg_stock_level": "Avg Stock Level", "avg_reorder_point": "Avg Reorder Point"}
    )
    out4 = images_dir / "inventory_grouped_bar_medium_002.png"
    plot_grouped_bar_chart(
        melted4,
        x_col="warehouse",
        hue_col="metric",
        y_col="units",
        title="Average Stock Level vs Average Reorder Point by Warehouse",
        xlabel="Warehouse",
        ylabel="Units",
        output_path=out4,
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="grouped_bar",
            difficulty="medium",
            image_path=_to_relative_posix(out4),
            question=_format_question(
                "Does WH-Gamma have an average stock level greater than twice its average "
                "reorder point? Answer true or false."
            ),
            ground_truth=gt4,
            verifier_type="boolean",
            tolerance=0.02,
            metadata_json={
                "labels": df4["warehouse"].tolist(),
                "values": df4.to_dict(orient="records"),
                "sql_query": q4.strip(),
                "seed": seed,
            },
        )
    )

    # 11. Hard (Bar, numeric): Lowest category total inventory value
    q5 = """
        SELECT category, ROUND(SUM(stock_level * unit_cost), 2) AS inventory_value
        FROM inventory_stock
        GROUP BY category
        ORDER BY inventory_value DESC;
    """
    df5 = fetch_dataframe(q5)
    df5["inventory_value"] = df5["inventory_value"].astype(float)
    labels5 = df5["category"].tolist()
    values5 = df5["inventory_value"].tolist()
    gt5 = _format_numeric(min(values5), decimals=2)
    out5 = images_dir / "inventory_bar_hard_001.png"
    plot_bar_chart(
        labels5,
        values5,
        title="Total Inventory Valuation by Category",
        xlabel="Category",
        ylabel="Inventory Value ($)",
        output_path=out5,
        hard_mode=True,
        monochrome_palette="Greens_r",
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="bar",
            difficulty="hard",
            image_path=_to_relative_posix(out5),
            question=_format_question(
                "What is the total inventory value of the lowest-valued category? "
                "Provide a numeric value without currency symbols."
            ),
            ground_truth=gt5,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels5, "values": values5, "sql_query": q5.strip(), "seed": seed},
        )
    )

    # 12. Hard (Bar, numeric): Total SKUs below reorder point across all warehouses
    q6 = """
        SELECT warehouse,
               COUNT(*) FILTER (WHERE stock_level < reorder_point) AS below_reorder_count
        FROM inventory_stock
        GROUP BY warehouse
        ORDER BY warehouse;
    """
    df6 = fetch_dataframe(q6)
    df6["below_reorder_count"] = df6["below_reorder_count"].astype(int)
    labels6 = df6["warehouse"].tolist()
    values6 = df6["below_reorder_count"].tolist()
    gt6 = _format_numeric(sum(values6), decimals=0)
    out6 = images_dir / "inventory_bar_hard_002.png"
    plot_bar_chart(
        labels6,
        values6,
        title="Count of Low-Stock SKUs by Warehouse",
        xlabel="Warehouse",
        ylabel="SKUs Below Reorder Point",
        output_path=out6,
        hard_mode=True,
        monochrome_palette="Greys_r",
    )
    tasks.append(
        TaskSpec(
            domain="inventory",
            chart_type="bar",
            difficulty="hard",
            image_path=_to_relative_posix(out6),
            question=_format_question(
                "Across all three warehouses combined, what is the total count of SKUs "
                "below their reorder point?"
            ),
            ground_truth=gt6,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels6, "values": values6, "sql_query": q6.strip(), "seed": seed},
        )
    )

    return tasks


def build_support_tasks(images_dir: Path, seed: int) -> list[TaskSpec]:
    """Generate 6 visual tasks for the support domain (2 Easy, 2 Medium, 2 Hard)."""
    tasks: list[TaskSpec] = []

    # 13. Easy (Bar, exact): Department with largest number of tickets
    q1 = """
        SELECT department, COUNT(*) AS ticket_count
        FROM support_tickets
        GROUP BY department
        ORDER BY ticket_count DESC;
    """
    df1 = fetch_dataframe(q1)
    df1["ticket_count"] = df1["ticket_count"].astype(int)
    labels1 = df1["department"].tolist()
    values1 = df1["ticket_count"].tolist()
    gt1 = str(df1.loc[df1["ticket_count"].idxmax(), "department"])
    out1 = images_dir / "support_bar_easy_001.png"
    plot_bar_chart(
        labels1,
        values1,
        title="Support Ticket Volume by Department",
        xlabel="Department",
        ylabel="Number of Tickets",
        output_path=out1,
        value_format="{:,.0f}",
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="bar",
            difficulty="easy",
            image_path=_to_relative_posix(out1),
            question=_format_question(
                "Which support department received the largest number of tickets?"
            ),
            ground_truth=gt1,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels1, "values": values1, "sql_query": q1.strip(), "seed": seed},
        )
    )

    # 14. Easy (Pie, exact): Priority with smallest share of tickets
    q2 = """
        SELECT priority, COUNT(*) AS ticket_count
        FROM support_tickets
        GROUP BY priority
        ORDER BY ticket_count DESC;
    """
    df2 = fetch_dataframe(q2)
    df2["ticket_count"] = df2["ticket_count"].astype(int)
    labels2 = df2["priority"].tolist()
    values2 = df2["ticket_count"].tolist()
    gt2 = str(df2.loc[df2["ticket_count"].idxmin(), "priority"])
    out2 = images_dir / "support_pie_easy_002.png"
    plot_pie_chart(
        labels2,
        values2,
        title="Support Ticket Distribution by Priority",
        output_path=out2,
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="pie",
            difficulty="easy",
            image_path=_to_relative_posix(out2),
            question=_format_question(
                "Which ticket priority level represents the smallest share of support tickets?"
            ),
            ground_truth=gt2,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels2, "values": values2, "sql_query": q2.strip(), "seed": seed},
        )
    )

    # 15. Medium (Grouped Bar, boolean): Technical vs Billing avg resolution hours
    q3 = """
        SELECT department, priority, ROUND(AVG(resolution_hours), 2) AS avg_resolution_hours
        FROM support_tickets
        GROUP BY department, priority
        ORDER BY department, priority;
    """
    df3 = fetch_dataframe(q3)
    df3["avg_resolution_hours"] = df3["avg_resolution_hours"].astype(float)
    piv3 = df3.pivot(index="priority", columns="department", values="avg_resolution_hours").fillna(0.0)
    tech_always_higher = bool((piv3["Technical"] > piv3["Billing"]).all())
    gt3 = "true" if tech_always_higher else "false"
    out3 = images_dir / "support_grouped_bar_medium_001.png"
    plot_grouped_bar_chart(
        df3,
        x_col="priority",
        hue_col="department",
        y_col="avg_resolution_hours",
        title="Average Resolution Hours by Priority and Department",
        xlabel="Priority",
        ylabel="Average Resolution Hours",
        output_path=out3,
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="grouped_bar",
            difficulty="medium",
            image_path=_to_relative_posix(out3),
            question=_format_question(
                "Did Technical support have higher average resolution hours than Billing "
                "across every priority level? Answer true or false."
            ),
            ground_truth=gt3,
            verifier_type="boolean",
            tolerance=0.02,
            metadata_json={
                "labels": piv3.index.tolist(),
                "values": piv3.to_dict(orient="index"),
                "sql_query": q3.strip(),
                "seed": seed,
            },
        )
    )

    # 16. Medium (Line, exact): Month with highest total ticket count
    q4 = """
        SELECT TO_CHAR(created_date, 'YYYY-MM') AS month,
               COUNT(*) AS ticket_count
        FROM support_tickets
        GROUP BY month
        ORDER BY month ASC;
    """
    df4 = fetch_dataframe(q4)
    df4["ticket_count"] = df4["ticket_count"].astype(int)
    labels4 = df4["month"].tolist()
    values4 = df4["ticket_count"].tolist()
    gt4 = str(df4.loc[df4["ticket_count"].idxmax(), "month"])
    out4 = images_dir / "support_line_medium_002.png"
    plot_line_chart(
        labels4,
        values4,
        title="Monthly Support Ticket Volume (2025–2026)",
        xlabel="Month (YYYY-MM)",
        ylabel="Ticket Count",
        output_path=out4,
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="line",
            difficulty="medium",
            image_path=_to_relative_posix(out4),
            question=_format_question(
                "In which month (YYYY-MM) did total support ticket volume reach its highest peak?"
            ),
            ground_truth=gt4,
            verifier_type="exact",
            tolerance=0.02,
            metadata_json={"labels": labels4, "values": values4, "sql_query": q4.strip(), "seed": seed},
        )
    )

    # 17. Hard (Bar, numeric): Sum of High and Critical priority tickets
    q5 = """
        SELECT priority, COUNT(*) AS ticket_count
        FROM support_tickets
        GROUP BY priority
        ORDER BY ticket_count DESC;
    """
    df5 = fetch_dataframe(q5)
    df5["ticket_count"] = df5["ticket_count"].astype(int)
    labels5 = df5["priority"].tolist()
    values5 = df5["ticket_count"].tolist()
    high_crit_sum = int(df5.loc[df5["priority"].isin(["High", "Critical"]), "ticket_count"].sum())
    gt5 = _format_numeric(high_crit_sum, decimals=0)
    out5 = images_dir / "support_bar_hard_001.png"
    plot_bar_chart(
        labels5,
        values5,
        title="Support Tickets by Priority Level",
        xlabel="Priority",
        ylabel="Ticket Count",
        output_path=out5,
        hard_mode=True,
        monochrome_palette="Purples_r",
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="bar",
            difficulty="hard",
            image_path=_to_relative_posix(out5),
            question=_format_question(
                "What is the sum of total tickets for High and Critical priorities?"
            ),
            ground_truth=gt5,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels5, "values": values5, "sql_query": q5.strip(), "seed": seed},
        )
    )

    # 18. Hard (Bar, numeric): Difference between slowest and fastest avg resolution hours
    q6 = """
        SELECT department, ROUND(AVG(resolution_hours), 2) AS avg_resolution_hours
        FROM support_tickets
        GROUP BY department
        ORDER BY avg_resolution_hours DESC;
    """
    df6 = fetch_dataframe(q6)
    df6["avg_resolution_hours"] = df6["avg_resolution_hours"].astype(float)
    labels6 = df6["department"].tolist()
    values6 = df6["avg_resolution_hours"].tolist()
    diff6 = max(values6) - min(values6)
    gt6 = _format_numeric(diff6, decimals=2)
    out6 = images_dir / "support_bar_hard_002.png"
    plot_bar_chart(
        labels6,
        values6,
        title="Average Ticket Resolution Time by Department",
        xlabel="Department",
        ylabel="Average Resolution Hours",
        output_path=out6,
        hard_mode=True,
        monochrome_palette="Oranges_r",
    )
    tasks.append(
        TaskSpec(
            domain="support",
            chart_type="bar",
            difficulty="hard",
            image_path=_to_relative_posix(out6),
            question=_format_question(
                "What is the difference in average resolution hours between the slowest "
                "and fastest departments?"
            ),
            ground_truth=gt6,
            verifier_type="numeric",
            tolerance=0.05,
            metadata_json={"labels": labels6, "values": values6, "sql_query": q6.strip(), "seed": seed},
        )
    )

    return tasks


def clear_existing_tasks(images_dir: Path) -> None:
    """Delete all rows in visual_tasks (cascading evaluations) and remove generated PNGs."""
    print("[generate_tasks] --clear specified: clearing visual_tasks and chart images...")
    execute_query("TRUNCATE TABLE visual_tasks RESTART IDENTITY CASCADE;")
    removed = 0
    for png_file in images_dir.glob("*.png"):
        png_file.unlink()
        removed += 1
    print(f"[generate_tasks] Removed {removed} existing PNG files from {images_dir}.")


def insert_tasks_idempotently(tasks: list[TaskSpec]) -> int:
    """Insert generated TaskSpecs into visual_tasks if their image_path does not exist yet."""
    existing_rows = execute_query("SELECT image_path FROM visual_tasks;", fetch=True)
    existing_paths = {row[0] for row in (existing_rows or [])}

    inserted = 0
    for task in tasks:
        if task.image_path in existing_paths:
            print(f"  [skip] {task.image_path} already exists in visual_tasks.")
            continue

        execute_query(
            """
            INSERT INTO visual_tasks (
                domain, chart_type, difficulty, image_path,
                question, ground_truth, verifier_type, tolerance, metadata_json
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb);
            """,
            (
                task.domain,
                task.chart_type,
                task.difficulty,
                task.image_path,
                task.question,
                task.ground_truth,
                task.verifier_type,
                task.tolerance,
                json.dumps(task.metadata_json),
            ),
        )
        inserted += 1
        print(
            f"  [ok]   {task.domain:<9} | {task.difficulty:<6} | {task.chart_type:<11} | "
            f"gt={task.ground_truth:<12} -> {task.image_path}"
        )
    return inserted


def generate_all_tasks(clear: bool = False, seed: int = 42) -> None:
    """Generate charts and register all 18 visual reasoning tasks in PostgreSQL."""
    random.seed(seed)
    np.random.seed(seed)

    images_dir = _get_images_dir()
    if clear:
        clear_existing_tasks(images_dir)

    builders: list[Callable[[Path, int], list[TaskSpec]]] = [
        build_sales_tasks,
        build_inventory_tasks,
        build_support_tasks,
    ]

    all_tasks: list[TaskSpec] = []
    for builder in builders:
        all_tasks.extend(builder(images_dir, seed))

    print(f"\n[generate_tasks] Generated {len(all_tasks)} chart tasks. Registering in DB...")
    inserted = insert_tasks_idempotently(all_tasks)
    print(
        f"\n[generate_tasks] Done. Inserted {inserted} new tasks "
        f"(total generated: {len(all_tasks)})."
    )


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for visual task generation."""
    parser = argparse.ArgumentParser(
        description="Generate charts and visual reasoning tasks from PostgreSQL."
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Clear existing visual_tasks rows and PNG files before regenerating.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed stored in task metadata (default: 42).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    generate_all_tasks(clear=args.clear, seed=args.seed)
