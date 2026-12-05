"""Data access and analytics for the dashboard (raw SQL via db/db_utils.py)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd
import plotly.express as px

from db.db_utils import fetch_dataframe

DIFF_ORDER = ["easy", "medium", "hard"]
DOMAINS = ["sales", "inventory", "support"]
ERROR_ORDER = ["none", "wrong_answer", "parse_failure", "type_mismatch", "api_error", "unverified"]
ERROR_COLORS = {
    "none": "#22c55e", "wrong_answer": "#ef4444", "parse_failure": "#f97316",
    "type_mismatch": "#a855f7", "api_error": "#64748b", "unverified": "#cbd5e1",
}
DIFF_COLORS = {"easy": "#22c55e", "medium": "#f59e0b", "hard": "#ef4444"}
MODEL_PALETTE = ["#7c3aed", "#2563eb", "#22d3ee", "#c4b5fd", "#f472b6", "#f59e0b", "#10b981", "#64748b"]


def model_colors(models: list[str]) -> dict[str, str]:
    """Stable colour per model, by rank order."""
    return {m: MODEL_PALETTE[i % len(MODEL_PALETTE)] for i, m in enumerate(models)}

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
        return cls(
            domain=params.get("domain", "All") or "All",
            difficulty=params.get("difficulty", "All") or "All",
            chart_type=params.get("chart_type", "All") or "All",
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
        parts = [f"{k}={v}" for k, v in vars(self).items() if v != "All"]
        return "&".join(parts)


def load_tasks() -> pd.DataFrame:
    return fetch_dataframe(_TASKS_SQL)


def load_evals() -> pd.DataFrame:
    df = fetch_dataframe(_EVALS_SQL)
    if df.empty:
        return df
    df["error_type"] = df["error_type"].fillna("unverified")
    df["correct"] = df["is_correct"].map(lambda v: v is True)
    df["latency_ms"] = pd.to_numeric(df["latency_ms"], errors="coerce")
    return df


def chart_types(tasks: pd.DataFrame) -> list[str]:
    return sorted(tasks["chart_type"].dropna().unique()) if not tasks.empty else []


def verified_only(evals: pd.DataFrame) -> pd.DataFrame:
    """Rows the verifier has scored (unverified rows don't count for accuracy)."""
    return evals[evals["error_type"] != "unverified"] if not evals.empty else evals


def model_accuracy(evals: pd.DataFrame) -> pd.Series:
    """Accuracy % per model over verified answers, best first (NaN = nothing verified yet)."""
    acc = verified_only(evals).groupby("model_name")["correct"].mean() * 100
    acc = acc.reindex(sorted(evals["model_name"].unique()))
    return acc.sort_values(ascending=False, na_position="last", kind="stable")


def kpis(tasks: pd.DataFrame, evals: pd.DataFrame) -> dict[str, Any]:
    out = {"total_tasks": len(tasks), "models": 0, "top_model": "—",
           "top_acc": 0.0, "avg_latency": None, "unverified": 0, "evaluations": len(evals),
           "verified": 0, "correct": 0, "overall_acc": 0.0}
    if evals.empty:
        return out
    acc = model_accuracy(evals)
    lat = evals.loc[evals["error_type"] != "api_error", "latency_ms"].mean()
    out.update(
        models=int(evals["model_name"].nunique()),
        top_model=str(acc.index[0]) if acc.notna().any() else "—",
        top_acc=round(float(acc.iloc[0]), 1) if acc.notna().any() else 0.0,
        avg_latency=None if pd.isna(lat) else int(round(lat)),
        unverified=int((evals["error_type"] == "unverified").sum()),
        verified=int((evals["error_type"] != "unverified").sum()),
        correct=int(evals["correct"].sum()),
        overall_acc=round(float(verified_only(evals)["correct"].mean() * 100), 1)
        if (evals["error_type"] != "unverified").any() else 0.0,
    )
    return out


def leaderboard_rows(evals: pd.DataFrame) -> list[dict[str, Any]]:
    """Per-model summary table rows, best first."""
    if evals.empty:
        return []
    g = evals.groupby("model_name")
    df = pd.DataFrame({
        "provider": g["provider"].first(),
        "total": g.size(),
        "correct": g["correct"].sum(),
        "verified": g["error_type"].apply(lambda e: int((e != "unverified").sum())),
        "api_errors": g["error_type"].apply(lambda e: int((e == "api_error").sum())),
        "accuracy": model_accuracy(evals),
        "latency": g["latency_ms"].median(),
    }).sort_values(["accuracy", "latency"], ascending=[False, True], na_position="last")
    colors = model_colors(list(model_accuracy(evals).index))
    rows = []
    for rank, (model, r) in enumerate(df.iterrows(), start=1):
        verified, total = int(r["verified"]), int(r["total"])
        acc = None if pd.isna(r["accuracy"]) else round(float(r["accuracy"]), 1)
        rows.append({
            "rank": rank, "model": model, "provider": r["provider"], "color": colors[model],
            "correct": int(r["correct"]), "total": total, "verified": verified,
            "api_errors": int(r["api_errors"]),
            "status": "Completed" if verified == total else "Pending",
            "tier": "none" if acc is None else "high" if acc >= 90 else "mid" if acc >= 75 else "low",
            "accuracy": acc,
            "latency": None if pd.isna(r["latency"]) else int(r["latency"]),
        })
    return rows


# --------------------------------------------------------------------------- #
# Charts (returned as Plotly JSON dicts, rendered client-side)
# --------------------------------------------------------------------------- #
_LAYOUT = dict(
    template="plotly_white", height=340, margin=dict(l=10, r=10, t=24, b=10),
    font=dict(family="Plus Jakarta Sans, Segoe UI, Arial, sans-serif", size=12, color="#475569"),
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
)


def _fig_json(fig) -> dict:
    fig.update_layout(**_LAYOUT)
    return json.loads(fig.to_json())


def build_charts(evals: pd.DataFrame) -> dict[str, dict]:
    if evals.empty:
        return {}
    acc = model_accuracy(evals)
    models = list(acc.index)

    colors = model_colors(models)
    lb = pd.DataFrame({"model": acc.index, "accuracy": acc.values}).dropna()
    fig_lb = px.bar(lb, x="model", y="accuracy", color="model", color_discrete_map=colors,
                    text=lb["accuracy"].map(lambda v: f"{v:.1f}%"),
                    labels={"accuracy": "", "model": ""})
    fig_lb.update_traces(textposition="outside", cliponaxis=False, width=0.7,
                         textfont=dict(size=13, color="#0f172a"))
    floor = max(0.0, float(acc.min()) - 20) if acc.notna().any() else 0.0
    fig_lb.update_yaxes(range=[floor - floor % 5, 104], ticksuffix="%", gridcolor="#eef0f6")
    fig_lb.update_layout(showlegend=False)

    ver = verified_only(evals)
    bd = (ver.groupby(["model_name", "difficulty"])["correct"].mean() * 100).reset_index()
    bd.columns = ["model", "difficulty", "accuracy"]
    fig_diff = px.bar(bd, x="model", y="accuracy", color="difficulty", barmode="group",
                      category_orders={"difficulty": DIFF_ORDER, "model": models},
                      color_discrete_map=DIFF_COLORS,
                      labels={"accuracy": "Accuracy (%)", "model": ""})
    fig_diff.update_yaxes(range=[0, 105])

    err = evals.groupby(["model_name", "error_type"]).size().reset_index(name="count")
    fig_err = px.bar(err, x="model_name", y="count", color="error_type",
                     category_orders={"error_type": ERROR_ORDER, "model_name": models},
                     color_discrete_map=ERROR_COLORS,
                     labels={"model_name": "", "count": "Evaluations", "error_type": ""})
    fig_err.update_layout(barmode="stack")

    lat = evals[evals["error_type"] != "api_error"].dropna(subset=["latency_ms"])
    fig_lat = px.box(lat, x="model_name", y="latency_ms", color="model_name",
                     category_orders={"model_name": models}, points="all",
                     color_discrete_map=colors,
                     labels={"latency_ms": "Latency (ms)", "model_name": ""})
    fig_lat.update_layout(showlegend=False)

    dom = (ver.groupby(["model_name", "domain"])["correct"].mean() * 100).reset_index()
    heat = dom.pivot(index="model_name", columns="domain", values="correct").reindex(
        [m for m in models if m in set(dom["model_name"])])
    fig_heat = px.imshow(heat, text_auto=".0f", color_continuous_scale=["#fee2e2", "#ede9fe", "#7c3aed"],
                         zmin=0, zmax=100, aspect="auto",
                         labels={"x": "", "y": "", "color": "Acc %"})

    return {
        "leaderboard": _fig_json(fig_lb), "difficulty": _fig_json(fig_diff),
        "errors": _fig_json(fig_err), "latency": _fig_json(fig_lat),
        "domain_heatmap": _fig_json(fig_heat),
    }


# --------------------------------------------------------------------------- #
# Comparison matrix
# --------------------------------------------------------------------------- #
def comparison_matrix(evals: pd.DataFrame) -> tuple[list[str], list[dict], list[str]]:
    """Return (models, task rows, summary cells) for the ✅/❌ matrix."""
    if evals.empty:
        return [], [], []
    models = list(model_accuracy(evals).index)
    lookup = {(r.task_id, r.model_name): (r.correct, r.error_type)
              for r in evals.itertuples(index=False)}
    tasks = (evals[["task_id", "domain", "difficulty", "chart_type", "question"]]
             .drop_duplicates("task_id").sort_values("task_id"))
    rows = []
    for t in tasks.itertuples(index=False):
        cells = []
        for m in models:
            hit = lookup.get((t.task_id, m))
            if hit is None:
                cells.append({"state": "missing", "title": "not evaluated"})
            else:
                state = "pending" if hit[1] == "unverified" else "pass" if hit[0] else "fail"
                cells.append({"state": state, "title": hit[1]})
        passed = sum(c["state"] == "pass" for c in cells)
        rows.append({"task_id": int(t.task_id), "domain": t.domain, "difficulty": t.difficulty,
                     "chart_type": t.chart_type, "question": t.question, "cells": cells,
                     "passed": passed, "attempted": sum(c["state"] in ("pass", "fail") for c in cells)})
    summary = []
    for i, _ in enumerate(models):
        att = sum(r["cells"][i]["state"] in ("pass", "fail") for r in rows)
        ok = sum(r["cells"][i]["state"] == "pass" for r in rows)
        summary.append(f"{ok}/{att} · {100 * ok / att:.0f}%" if att else "—")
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
            "parsed_answer": r.parsed_answer, "error_type": r.error_type,
            "latency_ms": None if pd.isna(r.latency_ms) else int(r.latency_ms),
            "raw_response": r.raw_response,
        })
    return out


def task_preview(tasks: pd.DataFrame, evals: pd.DataFrame) -> Optional[dict]:
    """Pick a sample task to showcase: the hardest-failing one, else the first."""
    if tasks.empty:
        return None
    task_id = int(tasks["task_id"].iloc[0])
    if not evals.empty:
        rate = evals.groupby("task_id")["correct"].mean().sort_values(kind="stable")
        task_id = int(rate.index[0])
    detail = task_detail(tasks, task_id)
    if detail is None:
        return None
    sub = evals[evals["task_id"] == task_id] if not evals.empty else evals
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
