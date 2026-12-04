"""Visual Task Factory - Streamlit dashboard.

Run from the project root:
    streamlit run module3_dashboard/app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import fetch_dataframe  # noqa: E402
from module3_dashboard.verifier import run_verification  # noqa: E402

st.set_page_config(page_title="Visual Task Factory", layout="wide", page_icon="📊")

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.5rem;}
    div[data-testid="stMetric"] {
        background: rgba(120,120,160,0.08); border: 1px solid rgba(120,120,160,0.25);
        border-radius: 12px; padding: 14px 18px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

ERROR_ORDER = ["none", "wrong_answer", "parse_failure", "type_mismatch", "api_error", "unverified"]
ERROR_COLORS = {
    "none": "#2ca02c", "wrong_answer": "#d62728", "parse_failure": "#ff7f0e",
    "type_mismatch": "#9467bd", "api_error": "#7f7f7f", "unverified": "#c7c7c7",
}
DIFF_ORDER = ["easy", "medium", "hard"]


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
@st.cache_data(ttl=60, show_spinner=False)
def load_tasks() -> pd.DataFrame:
    return fetch_dataframe(
        """SELECT task_id, domain, chart_type, difficulty, image_path, question,
                  ground_truth, verifier_type, tolerance, metadata_json
           FROM visual_tasks ORDER BY task_id"""
    )


@st.cache_data(ttl=60, show_spinner=False)
def load_evals() -> pd.DataFrame:
    df = fetch_dataframe(
        """SELECT e.eval_id, e.task_id, e.model_name, e.provider, e.raw_response,
                  e.parsed_answer, e.is_correct, e.error_type, e.latency_ms,
                  t.domain, t.chart_type, t.difficulty, t.question
           FROM model_evaluations e JOIN visual_tasks t ON t.task_id = e.task_id"""
    )
    if not df.empty:
        df["error_type"] = df["error_type"].fillna("unverified")
        df["correct"] = df["is_correct"].map(lambda v: bool(v) if v is not None and not pd.isna(v) else False)
        df["latency_ms"] = pd.to_numeric(df["latency_ms"], errors="coerce")
    return df


def apply_filters(df: pd.DataFrame, domain: str, diff: str, chart: str) -> pd.DataFrame:
    if df.empty:
        return df
    if domain != "All":
        df = df[df["domain"] == domain]
    if diff != "All":
        df = df[df["difficulty"] == diff]
    if chart != "All":
        df = df[df["chart_type"] == chart]
    return df


try:
    tasks_all = load_tasks()
    evals_all = load_evals()
except Exception as exc:  # noqa: BLE001
    st.error(f"Could not connect to the database: {exc}")
    st.stop()

# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.title("📊 Visual Task Factory")
    st.caption("VLM chart-reasoning benchmark")
    st.subheader("Filters")
    f_domain = st.selectbox("Domain", ["All", "sales", "inventory", "support"])
    f_diff = st.selectbox("Difficulty", ["All"] + DIFF_ORDER)
    charts = sorted(tasks_all["chart_type"].dropna().unique()) if not tasks_all.empty else []
    f_chart = st.selectbox("Chart Type", ["All"] + list(charts))
    st.divider()
    if st.button("⚡ Run Verifier Now", use_container_width=True, type="primary"):
        with st.spinner("Verifying model answers..."):
            try:
                summary = run_verification()
                st.session_state["verify_toast"] = (
                    f"Verified {summary['total']} answers — "
                    f"{summary['correct']} correct ({summary['accuracy_pct']}%)"
                )
            except Exception as exc:  # noqa: BLE001
                st.session_state["verify_toast"] = f"Verifier failed: {exc}"
        st.cache_data.clear()
        st.rerun()
    if st.button("🔄 Refresh Data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

toast_msg = st.session_state.pop("verify_toast", None)
if toast_msg:
    st.toast(toast_msg, icon="⚡")

tasks = apply_filters(tasks_all, f_domain, f_diff, f_chart)
evals = apply_filters(evals_all, f_domain, f_diff, f_chart)

st.title("Visual Task Factory — Model Benchmark Dashboard")

# --------------------------------------------------------------------------- #
# Section 1: KPIs
# --------------------------------------------------------------------------- #
if not evals.empty:
    acc = (evals.groupby("model_name")["correct"].mean() * 100).sort_values(ascending=False)
    top_model, top_acc = str(acc.index[0]), float(acc.iloc[0])
    avg_lat = evals.loc[evals["error_type"] != "api_error", "latency_ms"].mean()
else:
    acc, top_model, top_acc, avg_lat = pd.Series(dtype=float), "—", 0.0, float("nan")

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Visual Tasks", len(tasks))
k2.metric("Models Benchmarked", int(evals["model_name"].nunique()) if not evals.empty else 0)
k3.metric("Top Performing Model", top_model, f"{top_acc:.1f}% accuracy", delta_color="off")
k4.metric("Avg Inference Latency", "—" if pd.isna(avg_lat) else f"{avg_lat:,.0f} ms")

if evals.empty:
    st.info("No evaluations match the current filters. Run Module 2, then the verifier.")
    st.stop()

unverified = int((evals["error_type"] == "unverified").sum())
if unverified:
    st.warning(f"{unverified} evaluations are not verified yet — click **⚡ Run Verifier Now**.")

models = list(acc.index)

# --------------------------------------------------------------------------- #
# Section 2: Visual analytics
# --------------------------------------------------------------------------- #
st.header("Visual Analytics")
c1, c2 = st.columns(2)

lb = pd.DataFrame({"model_name": acc.index, "accuracy": acc.values}).sort_values("accuracy")
fig_lb = px.bar(
    lb, x="accuracy", y="model_name", orientation="h",
    text=lb["accuracy"].map(lambda v: f"{v:.1f}%"),
    color="accuracy", color_continuous_scale="Viridis", range_color=[0, 100],
    labels={"accuracy": "Accuracy (%)", "model_name": ""},
    title="Model Accuracy Leaderboard",
)
fig_lb.update_layout(xaxis_range=[0, 110], coloraxis_showscale=False, height=420)
c1.plotly_chart(fig_lb, use_container_width=True)

by_diff = (evals.groupby(["model_name", "difficulty"])["correct"].mean() * 100).reset_index()
by_diff.columns = ["model_name", "difficulty", "accuracy"]
fig_diff = px.bar(
    by_diff, x="model_name", y="accuracy", color="difficulty", barmode="group",
    category_orders={"difficulty": DIFF_ORDER, "model_name": models},
    color_discrete_map={"easy": "#2ca02c", "medium": "#ffbf00", "hard": "#d62728"},
    labels={"accuracy": "Accuracy (%)", "model_name": ""},
    title="Accuracy Breakdown by Difficulty",
)
fig_diff.update_layout(yaxis_range=[0, 105], height=420)
c2.plotly_chart(fig_diff, use_container_width=True)

# --------------------------------------------------------------------------- #
# Section 3: Error taxonomy & latency
# --------------------------------------------------------------------------- #
st.header("Error Taxonomy & Latency")
c3, c4 = st.columns([3, 2])
err = evals.groupby(["model_name", "error_type"]).size().reset_index(name="count")
fig_err = px.bar(
    err, x="model_name", y="count", color="error_type",
    category_orders={"error_type": ERROR_ORDER, "model_name": models},
    color_discrete_map=ERROR_COLORS, labels={"model_name": "", "count": "Evaluations"},
    title="Error Types per Model",
)
fig_err.update_layout(barmode="stack", height=420)
c3.plotly_chart(fig_err, use_container_width=True)

lat = evals[evals["error_type"] != "api_error"].dropna(subset=["latency_ms"])
fig_lat = px.box(
    lat, x="model_name", y="latency_ms", color="model_name",
    category_orders={"model_name": models},
    labels={"latency_ms": "Latency (ms)", "model_name": ""}, title="Latency Distribution",
)
fig_lat.update_layout(showlegend=False, height=420)
c4.plotly_chart(fig_lat, use_container_width=True)

# --------------------------------------------------------------------------- #
# Section 4: Comparison matrix
# --------------------------------------------------------------------------- #
st.header("Live Comparison Matrix")
idx = ["task_id", "domain", "difficulty", "question"]
pivot = (
    evals.assign(score=evals["correct"].astype(int))
    .pivot_table(index=idx, columns="model_name", values="score", aggfunc="max")
    .reindex(columns=models)
)
matrix = pivot.apply(lambda col: col.map(lambda v: "—" if pd.isna(v) else ("✅" if v == 1 else "❌")))
matrix = matrix.reset_index()
matrix["task_id"] = matrix["task_id"].astype(str)
summary_row = {"task_id": "", "domain": "", "difficulty": "", "question": "TOTAL SCORE (accuracy)"}
for m in models:
    attempted = int(pivot[m].notna().sum())
    correct = int(pivot[m].fillna(0).sum())
    pct = 100 * correct / attempted if attempted else 0.0
    summary_row[m] = f"{correct}/{attempted} ({pct:.0f}%)"
matrix = pd.concat([matrix, pd.DataFrame([summary_row])], ignore_index=True)
matrix.columns = [str(c) for c in matrix.columns]
st.dataframe(
    matrix, use_container_width=True, hide_index=True,
    height=min(36 * (len(matrix) + 1) + 4, 720),
    column_config={"question": st.column_config.TextColumn(width="large")},
)

# --------------------------------------------------------------------------- #
# Section 5: Failure inspector
# --------------------------------------------------------------------------- #
st.header("🔍 Interactive Failure Inspector")
failed_only = st.toggle("Show Failed Tasks Only", value=False)
task_ids = sorted(int(t) for t in evals["task_id"].unique())
if failed_only:
    all_correct = evals.groupby("task_id")["correct"].all()
    task_ids = [t for t in task_ids if not bool(all_correct.get(t, True))]

tmap = tasks_all.set_index("task_id")
task_ids = [t for t in task_ids if t in tmap.index]

if not task_ids:
    st.success("No failed tasks under the current filters 🎉")
else:
    labels = {
        t: f"#{t} · {tmap.at[t, 'domain']} · {tmap.at[t, 'difficulty']} · {tmap.at[t, 'chart_type']}"
        for t in task_ids
    }
    sel = st.selectbox("Select a task", task_ids, format_func=lambda t: labels[t])
    task = tmap.loc[sel]

    left, right = st.columns(2)
    img = Path(str(task["image_path"]))
    if not img.is_absolute():
        img = PROJECT_ROOT / img
    if img.exists():
        left.image(str(img), use_container_width=True)
    else:
        left.warning(f"Image not found: {task['image_path']}")

    with right:
        st.markdown("**Question**")
        st.write(task["question"])
        st.markdown(
            f"**Ground Truth:** `{task['ground_truth']}`  ·  "
            f"verifier: `{task['verifier_type']}`  ·  tolerance: `{task['tolerance']}`"
        )
        meta = task["metadata_json"]
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                pass
        st.markdown("**metadata_json**")
        st.json(meta, expanded=False)

    st.markdown("**Model responses**")
    rows = evals.loc[
        evals["task_id"] == sel,
        ["model_name", "correct", "parsed_answer", "error_type", "latency_ms", "raw_response"],
    ].copy()
    rows["correct"] = rows["correct"].map({True: "✅", False: "❌"})
    st.dataframe(
        rows.sort_values("model_name"), use_container_width=True, hide_index=True,
        column_config={"raw_response": st.column_config.TextColumn(width="large")},
    )
