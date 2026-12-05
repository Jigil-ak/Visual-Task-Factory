"""Views for the Visual Task Factory benchmark dashboard."""

from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from module3_dashboard.verifier import run_verification

from . import data

log = logging.getLogger(__name__)


def _load(request: HttpRequest):
    """Load tasks/evals, apply sidebar filters, and build shared context."""
    filters = data.Filters.from_request(request.GET)
    tasks_all, evals_all = data.load_tasks(), data.load_evals()
    ctx = {
        "filters": filters,
        "qs": filters.querystring(),
        "domains": data.DOMAINS,
        "difficulties": data.DIFF_ORDER,
        "chart_types": data.chart_types(tasks_all),
    }
    return tasks_all, filters.apply(tasks_all), filters.apply(evals_all), ctx


def _db_error(request: HttpRequest, exc: Exception) -> HttpResponse:
    log.exception("Database error")
    detail = str(exc) if settings.DEBUG else None
    return render(request, "benchmark/db_error.html", {
        "error": "The dashboard could not load benchmark data. Check the database connection and schema.",
        "detail": detail,
    }, status=503)


def dashboard(request: HttpRequest) -> HttpResponse:
    try:
        _, tasks, evals, ctx = _load(request)
    except Exception as exc:  # noqa: BLE001
        return _db_error(request, exc)
    ctx.update(
        page="dashboard",
        kpi=data.kpis(tasks, evals),
        charts=data.build_charts(evals, tasks),
        leaderboard=data.leaderboard_rows(evals, len(tasks)),
        preview=data.task_preview(tasks, evals),
    )
    return render(request, "benchmark/dashboard.html", ctx)


def matrix(request: HttpRequest) -> HttpResponse:
    try:
        _, tasks, evals, ctx = _load(request)
    except Exception as exc:  # noqa: BLE001
        return _db_error(request, exc)
    models, rows, summary = data.comparison_matrix(tasks, evals)
    query = request.GET.get("q", "").strip()
    ctx.update(page="matrix", models=models, rows=data.search_tasks(rows, query),
               summary=summary, query=query, total_rows=len(rows))
    return render(request, "benchmark/matrix.html", ctx)


def inspector(request: HttpRequest) -> HttpResponse:
    try:
        _, tasks, evals, ctx = _load(request)
    except Exception as exc:  # noqa: BLE001
        return _db_error(request, exc)

    failed_only = request.GET.get("failed") == "1"
    ids = sorted(int(task_id) for task_id in tasks["task_id"].unique()) if not tasks.empty else []
    if failed_only:
        issue_rows = evals[evals["state"].isin(["wrong", "parse_failure", "type_mismatch", "api_error", "unverified"])]
        issue_ids = set(int(task_id) for task_id in issue_rows["task_id"].unique())
        ids = [task_id for task_id in ids if task_id in issue_ids]

    options = []
    for t in ids:
        d = data.task_detail(tasks, t)
        if d:
            has_results = not evals[evals["task_id"] == t].empty
            suffix = "" if has_results else " · no evaluations"
            options.append({"id": t, "label": f"#{t} · {d['domain']} · {d['difficulty']} · {d['chart_type']}{suffix}"})

    try:
        selected = int(request.GET.get("task", ""))
    except ValueError:
        selected = None
    if selected not in ids:
        selected = ids[0] if ids else None

    ctx.update(
        page="inspector", failed_only=failed_only, options=options, selected=selected,
        task=data.task_detail(tasks, selected) if selected else None,
        task_evals=data.task_evaluations(evals, selected) if selected else [],
    )
    return render(request, "benchmark/inspector.html", ctx)


@require_POST
def verify(request: HttpRequest) -> HttpResponse:
    try:
        s = run_verification()
        messages.success(
            request,
            f"Verified {s['total']} answers — {s['correct']} correct ({s['accuracy_pct']}%).",
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("Verifier failed")
        detail = f" {exc}" if settings.DEBUG else " Check the server logs for details."
        messages.error(request, f"Verifier failed.{detail}")
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "benchmark:dashboard")


def task_image(request: HttpRequest, task_id: int) -> FileResponse:
    """Serve a task's chart image, restricted to the dataset folder."""
    try:
        tasks = data.load_tasks()
    except Exception as exc:  # noqa: BLE001
        raise Http404("Database unavailable") from exc
    row = tasks[tasks["task_id"] == task_id]
    if row.empty:
        raise Http404("Unknown task")
    path = Path(str(row.iloc[0]["image_path"]))
    if not path.is_absolute():
        path = settings.PROJECT_ROOT / path
    path = path.resolve()
    if not path.is_relative_to(settings.IMAGES_ROOT) or not path.is_file():
        raise Http404("Image not found")
    return FileResponse(open(path, "rb"))
