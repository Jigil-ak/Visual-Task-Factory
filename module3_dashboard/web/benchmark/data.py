"""Data access and analytics for the dashboard (raw SQL via db/db_utils.py)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd
import plotly.express as px

from db.db_utils import fetch_dataframe

DIFF_ORDER = ["easy", "medium", "hard"]
DOMAINS = ["sales", "inventory", "support", "clock"]
CHART_TYPES = ["bar", "pie", "line", "grouped_bar", "clock"]
ERROR_ORDER = ["none", "wrong_answer", "parse_failure", "type_mismatch", "api_error", "unverified"]
ERROR_COLORS = {
    "none": "#22c55e", "wrong_answer": "#ef4444", "parse_failure": "#f97316",
    "type_mismatch": "#a855f7", "api_error": "#64748b", "unverified": "#cbd5e1",
}
MODEL_PALETTE = ["#7c3aed", "#2563eb", "#22d3ee", "#c4b5fd", "#f472b6", "#f59e0b", "#10b981", "#64748b"]
DIFF_COLORS = {"easy": "#22c55e", "medium": "#eab308", "hard": "#ef4444"}

_TASKS_SQL = """
    SELECT task_id, domain, chart_type, difficulty, image_path, question,
           ground_truth, verifier_type, tolerance, metadata_json
    FROM visual_tasks ORDER BY task_id
"""
_EVALS_SQL = """
    SELECT e.eval_id, e.task_id, e.model_name, e.provider, e.raw_response,
           e.parsed_answer, e.is_correct, e.error_type, e.latency_ms,
           t.domain, t.chart_type, t.difficulty, t.question
    FROM model_evaluations e JOIN visual_tasks t ON t.task_id = e.task_id
"""


@dataclass
class Filters:
    domain: str = "All"
    difficulty: str = "All"
    chart_type: str = "All"

    @classmethod
    def from_request(cls, params) -> "Filters":
        domain = params.get("domain", "All") or "All"
        difficulty = params.get("difficulty", "All") or "All"
        chart_type = params.get("chart_type", "All") or "All"
        return cls(
            domain=domain if domain in DOMAINS else "All",
            difficulty=difficulty if difficulty in DIFF_ORDER else "All",
            chart_type=chart_type if chart_type in CHART_TYPES else "All",
        )

    def apply(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df
        if self.domain != "All":
            df = df[df["domain"] == self.domain]
        if self.difficulty != "All":
            df = df[df["difficulty"] == self.difficulty]
        if self.chart_type != "All":
            df = df[df["chart_type"] == self.chart_type]
        return df

    def querystring(self) -> str:
        from urllib.parse import urlencode

        return urlencode({k: v for k, v in vars(self).items() if v != "All"})


def load_tasks() -> pd.DataFrame:
    return fetch_dataframe(_TASKS_SQL)


def load_evals() -> pd.DataFrame:
    df = fetch_dataframe(_EVALS_SQL)
    if df.empty:
        return df
    df["error_type"] = df["error_type"].fillna("unverified")
    verified_types = {"none", "wrong_answer", "parse_failure", "type_mismatch"}
    df["verified"] = df["error_type"].isin(verified_types)
    df["api_error"] = df["error_type"].eq("api_error")
    df["correct"] = df["verified"] & df["is_correct"].fillna(False).astype(bool)
    df["state"] = "unverified"
    df.loc[df["api_error"], "state"] = "api_error"
    df.loc[df["error_type"].eq("parse_failure"), "state"] = "parse_failure"
    df.loc[df["error_type"].eq("type_mismatch"), "state"] = "type_mismatch"
    df.loc[df["verified"] & ~df["correct"] & ~df["error_type"].isin({"parse_failure", "type_mismatch"}), "state"] = "wrong"
    df.loc[df["correct"], "state"] = "correct"
    df["latency_ms"] = pd.to_numeric(df["latency_ms"], errors="coerce")
    return df


def model_colors(models: list[str]) -> dict[str, str]:
    """Stable colour per model, in the order given."""
    return {m: MODEL_PALETTE[i % len(MODEL_PALETTE)] for i, m in enumerate(models)}


def chart_types(tasks: pd.DataFrame) -> list[str]:
    return sorted(tasks["chart_type"].dropna().unique()) if not tasks.empty else []


def model_accuracy(evals: pd.DataFrame) -> pd.Series:
    """Verified answer accuracy % per model; API and unverified rows are excluded."""
    if evals.empty or "verified" not in evals:
        return pd.Series(dtype=float)
    scored = evals[evals["verified"]]
    if scored.empty:
        return pd.Series(dtype=float)
    return (scored.groupby("model_name")["correct"].mean() * 100).sort_values(ascending=False)


def kpis(tasks: pd.DataFrame, evals: pd.DataFrame) -> dict[str, Any]:
    total = len(evals)
    api_errors = int(evals["api_error"].sum()) if total and "api_error" in evals else 0
    verified = int(evals["verified"].sum()) if total and "verified" in evals else 0
    out = {
        "total_tasks": len(tasks),
        "models": int(evals["model_name"].nunique()) if total else 0,
        "top_model": "—", "top_acc": None, "avg_latency": None,
        "verified": verified, "unverified": max(total - api_errors - verified, 0),
        "api_errors": api_errors, "evaluations": total,
        "api_success_pct": round(100 * (total - api_errors) / total, 1) if total else None,
        "overall_acc": None,
    }
    if evals.empty:
        return out
    if verified:
        out["overall_acc"] = round(100 * float(evals.loc[evals["verified"], "correct"].mean()), 1)
    latencies = evals.loc[~evals["api_error"], "latency_ms"].dropna()
    scorecard = leaderboard_rows(evals, len(tasks))
    if scorecard and scorecard[0]["accuracy"] is not None:
        out["top_model"] = scorecard[0]["model"]
        out["top_acc"] = scorecard[0]["accuracy"]
    if not latencies.empty:
        out["avg_latency"] = int(round(float(latencies.mean())))
    return out


def leaderboard_rows(evals: pd.DataFrame, task_count: int) -> list[dict[str, Any]]:
    """Per-model verified accuracy, coverage, API errors, and latency."""
    if evals.empty:
        return []
    g = evals.groupby("model_name")
    rows = []
    for model, group in g:
        verified = group[group["verified"]]
        correct = int(verified["correct"].sum())
        verified_count = len(verified)
        attempts = int(group["task_id"].nunique())
        latencies = group.loc[~group["api_error"], "latency_ms"].dropna()
        rows.append({
            "model": str(model), "provider": str(group["provider"].iloc[0]),
            "attempts": attempts, "verified": verified_count, "correct": correct,
            "api_errors": int(group["api_error"].sum()),
            "wrong_answers": int(group["error_type"].eq("wrong_answer").sum()),
            "parse_failures": int(group["error_type"].eq("parse_failure").sum()),
            "type_mismatches": int(group["error_type"].eq("type_mismatch").sum()),
            "pending": int(group["state"].eq("unverified").sum()),
            "accuracy": round(100 * correct / verified_count, 1) if verified_count else None,
            "coverage_pct": round(100 * attempts / task_count, 1) if task_count else 0,
            "latency": int(round(float(latencies.median()))) if not latencies.empty else None,
        })
    rows.sort(key=lambda row: (
        row["accuracy"] is None,
        -row["coverage_pct"],
        row["api_errors"],
        -(row["accuracy"] if row["accuracy"] is not None else 0),
        row["latency"] if row["latency"] is not None else float("inf"),
    ))
    colors = model_colors([row["model"] for row in rows])
    for row in rows:
        acc = row["accuracy"]
        row["color"] = colors[row["model"]]
        row["tier"] = "none" if acc is None else "high" if acc >= 90 else "mid" if acc >= 75 else "low"
        row["status"] = "Pending" if row["pending"] else "Completed" if row["attempts"] >= task_count else "Partial"
    return [{"rank": rank, **row} for rank, row in enumerate(rows, start=1)]


# --------------------------------------------------------------------------- #
# Charts (returned as Plotly JSON dicts, rendered client-side)
# --------------------------------------------------------------------------- #
_LAYOUT = dict(
    template="plotly_white", height=340, margin=dict(l=10, r=10, t=24, b=10),
    font=dict(family="Plus Jakarta Sans, Segoe UI, Arial, sans-serif", size=11, color="#64748b", weight=400),
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    xaxis=dict(tickfont=dict(size=10, color="#64748b", weight=400), title_font=dict(size=11, color="#475569", weight=400)),
    yaxis=dict(tickfont=dict(size=10, color="#64748b", weight=400), title_font=dict(size=11, color="#475569", weight=400)),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text="",
                font=dict(size=10, color="#475569", weight=400)),
)


def _fig_json(fig) -> dict:
    fig.update_layout(**_LAYOUT)
    return json.loads(fig.to_json())


def build_charts(evals: pd.DataFrame, tasks: Optional[pd.DataFrame] = None) -> dict[str, dict]:
    charts: dict[str, dict] = {}
    if tasks is not None and not tasks.empty:
        task_counts = tasks.groupby("chart_type").size().reindex(CHART_TYPES, fill_value=0).reset_index()
        task_counts.columns = ["chart_type", "tasks"]
        fig_types = px.bar(
            task_counts[task_counts["tasks"] > 0], x="chart_type", y="tasks",
            labels={"chart_type": "Chart type", "tasks": "Tasks"},
            color_discrete_sequence=["#7c3aed"],
        )
        fig_types.update_layout(showlegend=False)
        charts["task_types"] = _fig_json(fig_types)
    if evals.empty:
        return charts
    verified = evals[evals["verified"]]
    accuracy = model_accuracy(evals)
    ranking_task_count = len(tasks) if tasks is not None else int(evals["task_id"].nunique())
    ranked_models = leaderboard_rows(evals, ranking_task_count)
    scored_models = [row["model"] for row in ranked_models if row["accuracy"] is not None]

    if not verified.empty:
        colors = model_colors(scored_models)
        leaderboard = pd.DataFrame({"model": accuracy.index, "accuracy": accuracy.values})
        fig_lb = px.bar(
            leaderboard, x="model", y="accuracy", color="model", color_discrete_map=colors,
            text=leaderboard["accuracy"].map(lambda value: f"{value:.1f}%"),
            labels={"accuracy": "", "model": ""},
        )
        fig_lb.update_traces(textposition="outside", cliponaxis=False, width=0.7,
                             textfont=dict(size=11, color="#334155", weight=400))
        floor = max(0.0, float(accuracy.min()) - 20)
        fig_lb.update_yaxes(range=[floor - floor % 5, 104], ticksuffix="%", gridcolor="#eef0f6")
        fig_lb.update_xaxes(tickangle=-20 if len(leaderboard) > 4 else 0, automargin=True)
        fig_lb.update_layout(showlegend=False)
        charts["leaderboard"] = _fig_json(fig_lb)

        by_difficulty = (verified.groupby(["model_name", "difficulty"])["correct"].mean() * 100).reset_index()
        by_difficulty.columns = ["model", "difficulty", "accuracy"]
        fig_diff = px.bar(
            by_difficulty, x="model", y="accuracy", color="difficulty", barmode="group",
            category_orders={"difficulty": DIFF_ORDER, "model": scored_models},
            color_discrete_map=DIFF_COLORS,
            labels={"accuracy": "Verified accuracy (%)", "model": ""},
        )
        fig_diff.update_yaxes(range=[0, 105], ticksuffix="%")
        fig_diff.update_xaxes(tickangle=-25, automargin=True)
        charts["difficulty"] = _fig_json(fig_diff)

        by_domain = (verified.groupby(["model_name", "domain"])["correct"].mean() * 100).reset_index()
        by_domain.columns = ["model", "domain", "accuracy"]
        heat = by_domain.pivot(index="model", columns="domain", values="accuracy").reindex(scored_models)
        fig_heat = px.imshow(
            heat, text_auto=".0f", color_continuous_scale=["#fee2e2", "#ede9fe", "#7c3aed"], zmin=0, zmax=100,
            aspect="auto", labels={"x": "", "y": "", "color": "Accuracy (%)"},
        )
        fig_heat.update_traces(textfont=dict(size=11, color="#334155", weight=400))
        charts["domain_heatmap"] = _fig_json(fig_heat)
        charts["domain_heatmap"]["layout"]["height"] = max(300, 46 * len(heat))

    outcomes = evals.groupby(["model_name", "error_type"]).size().reset_index(name="count")
    all_models = [row["model"] for row in ranked_models]
    fig_err = px.bar(
        outcomes, x="model_name", y="count", color="error_type",
        category_orders={"error_type": ERROR_ORDER, "model_name": all_models},
        color_discrete_map=ERROR_COLORS,
        labels={"model_name": "", "count": "Evaluation records", "error_type": "Outcome"},
    )
    fig_err.update_layout(barmode="stack")
    fig_err.update_xaxes(tickangle=-25, automargin=True)
    charts["errors"] = _fig_json(fig_err)

    latency = evals.loc[~evals["api_error"]].dropna(subset=["latency_ms"])
    if not latency.empty:
        fig_lat = px.box(
            latency, x="model_name", y="latency_ms", color="model_name",
            category_orders={"model_name": all_models}, points="all",
            color_discrete_map=model_colors(list(accuracy.index) + [m for m in all_models if m not in accuracy.index]),
            labels={"latency_ms": "Latency (ms)", "model_name": ""},
        )
        fig_lat.update_layout(showlegend=False)
        fig_lat.update_xaxes(tickangle=-25, automargin=True)
        charts["latency"] = _fig_json(fig_lat)
    return charts


# --------------------------------------------------------------------------- #
# Comparison matrix
# --------------------------------------------------------------------------- #
def comparison_matrix(tasks: pd.DataFrame, evals: pd.DataFrame) -> tuple[list[str], list[dict], list[dict]]:
    """Return task/model cells with distinct verified, failed, API, and missing states."""
    if evals.empty:
        return [], [], []
    models = [row["model"] for row in leaderboard_rows(evals, len(tasks))]
    lookup = {
        (int(row.task_id), row.model_name): (row.state, row.error_type)
        for row in evals.itertuples(index=False)
    }
    tasks = tasks[["task_id", "domain", "difficulty", "chart_type", "question"]].drop_duplicates("task_id").sort_values("task_id")
    rows = []
    for task in tasks.itertuples(index=False):
        cells = []
        for model in models:
            hit = lookup.get((int(task.task_id), model))
            if hit is None:
                cells.append({"state": "missing", "mark": "—", "label": "Not evaluated", "title": "No evaluation record"})
            else:
                state = hit[0]
                labels = {"correct": ("✓", "Correct"), "wrong": ("×", "Wrong answer"),
                          "parse_failure": ("P", "Parse failure"), "type_mismatch": ("T", "Type mismatch"),
                          "api_error": ("!", "API error"), "unverified": ("?", "Unverified")}
                mark, label = labels[state]
                cells.append({"state": state, "mark": mark, "label": label, "title": hit[1] or label})
        verified_count = sum(c["state"] in {"correct", "wrong", "parse_failure", "type_mismatch"} for c in cells)
        correct_count = sum(c["state"] == "correct" for c in cells)
        api_errors = sum(c["state"] == "api_error" for c in cells)
        rows.append({
            "task_id": int(task.task_id), "domain": task.domain, "difficulty": task.difficulty,
            "chart_type": task.chart_type, "question": task.question, "cells": cells,
            "correct": correct_count, "verified": verified_count, "api_errors": api_errors,
            "attempted": sum(c["state"] != "missing" for c in cells),
        })
    summary = []
    total_tasks = len(tasks)
    for index, _ in enumerate(models):
        column = [row["cells"][index]["state"] for row in rows]
        verified_count = sum(state in {"correct", "wrong", "parse_failure", "type_mismatch"} for state in column)
        correct_count = sum(state == "correct" for state in column)
        summary.append({
            "correct": correct_count, "verified": verified_count,
            "accuracy": round(100 * correct_count / verified_count, 1) if verified_count else None,
            "coverage": sum(state != "missing" for state in column),
            "tasks": total_tasks,
            "api_errors": sum(state == "api_error" for state in column),
        })
    return models, rows, summary


# --------------------------------------------------------------------------- #
# Inspector
# --------------------------------------------------------------------------- #
def task_detail(tasks: pd.DataFrame, task_id: int) -> Optional[dict]:
    match = tasks[tasks["task_id"] == task_id]
    if match.empty:
        return None
    t = match.iloc[0].to_dict()
    meta = t.get("metadata_json")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            pass
    t["metadata_pretty"] = json.dumps(meta, indent=2, default=str)
    return t


def task_evaluations(evals: pd.DataFrame, task_id: int) -> list[dict]:
    rows = evals[evals["task_id"] == task_id].sort_values("model_name")
    out = []
    for r in rows.itertuples(index=False):
        out.append({
            "model": r.model_name, "provider": r.provider, "correct": bool(r.correct),
            "state": r.state,
            "parsed_answer": r.parsed_answer, "error_type": r.error_type,
            "latency_ms": None if pd.isna(r.latency_ms) else int(r.latency_ms),
            "raw_response": r.raw_response,
        })
    return out


def task_preview(tasks: pd.DataFrame, evals: pd.DataFrame) -> Optional[dict]:
    """Sample task for the preview card: the one models get wrong most, else the first."""
    if tasks.empty:
        return None
    task_id = int(tasks["task_id"].iloc[0])
    scored = evals[evals["verified"]] if not evals.empty and "verified" in evals else evals
    if not scored.empty:
        rate = scored.groupby("task_id")["correct"].mean().sort_values(kind="stable")
        rate = rate[rate.index.isin(tasks["task_id"])]
        if not rate.empty:
            task_id = int(rate.index[0])
    detail = task_detail(tasks, task_id)
    if detail is None:
        return None
    sub = scored[scored["task_id"] == task_id] if not scored.empty else scored
    detail["models_correct"] = int(sub["correct"].sum()) if not sub.empty else 0
    detail["models_total"] = len(sub)
    return detail


def search_tasks(rows: list[dict], query: str) -> list[dict]:
    """Filter matrix rows by task id, question, domain, chart type or difficulty."""
    q = query.strip().lower().lstrip("#")
    if not q:
        return rows
    return [r for r in rows if q == str(r["task_id"]) or any(
        q in str(r[k]).lower() for k in ("question", "domain", "chart_type", "difficulty"))]
