"""Views for the Visual Task Factory benchmark dashboard."""

from __future__ import annotations

import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST
from PIL import Image, ImageOps, UnidentifiedImageError

from module2_router.model_clients import VLMRouter
from module2_router.run_evaluations import DEFAULT_RECOMMENDED_MODELS
from module3_dashboard.verifier import run_verification

from . import data
from . import manual_data

log = logging.getLogger(__name__)
MAX_PLAYGROUND_IMAGE_BYTES = 10 * 1024 * 1024
MAX_PLAYGROUND_IMAGE_PIXELS = 30_000_000


def _load(request: HttpRequest):
    """Load tasks/evals, apply sidebar filters, and build shared context."""
    filters = data.Filters.from_request(request.GET)
    tasks_all, evals_all = data.load_tasks(), data.load_evals()
    ctx = {
        "filters": filters,
        "qs": filters.querystring(),
        "domains": sorted(set(data.DOMAINS) | set(tasks_all["domain"].dropna().unique())) if not tasks_all.empty else data.DOMAINS,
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


def _normalize_playground_upload(upload) -> tuple[str, bytes]:
    if upload.size > MAX_PLAYGROUND_IMAGE_BYTES:
        raise ValueError("Choose an image smaller than 10 MB.")
    raw = upload.read()
    try:
        with Image.open(BytesIO(raw)) as check:
            if check.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Use a PNG, JPEG, or WebP image.")
            check.verify()
        with Image.open(BytesIO(raw)) as source:
            if source.width * source.height > MAX_PLAYGROUND_IMAGE_PIXELS:
                raise ValueError("The image dimensions are too large (maximum 30 megapixels).")
            source = ImageOps.exif_transpose(source)
            image = source.convert("RGBA" if "A" in source.getbands() else "RGB")
            output = BytesIO()
            image.save(output, format="PNG", optimize=True)
            normalized = output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("That file could not be read as a supported image.") from exc
    if len(normalized) > MAX_PLAYGROUND_IMAGE_BYTES:
        raise ValueError("The normalized image is larger than 10 MB.")
    original_name = upload.name.replace("\\", "/").rsplit("/", 1)[-1]
    stem = Path(original_name).stem[:100] or "playground-image"
    return f"{stem}.png", normalized


def _dataset_case_image(task_id: int) -> tuple[str, bytes]:
    tasks = data.load_tasks()
    matches = tasks[tasks["task_id"] == task_id]
    if matches.empty:
        raise ValueError("Choose an image from the project dataset.")
    path = Path(str(matches.iloc[0]["image_path"]))
    if not path.is_absolute():
        path = settings.PROJECT_ROOT / path
    path = path.resolve()
    if not path.is_relative_to(settings.IMAGES_ROOT) or not path.is_file():
        raise ValueError("That dataset image is unavailable on this checkout.")
    return path.name, path.read_bytes()


def _run_playground_case(request: HttpRequest, case_id: int, model_name: str) -> bool:
    if model_name not in DEFAULT_RECOMMENDED_MODELS:
        raise ValueError("Choose a model from the available model list.")
    case = manual_data.get_case_for_run(case_id)
    if not case:
        raise ValueError("That Playground case no longer exists.")

    temp_path: Path | None = None
    try:
        with NamedTemporaryFile(suffix=".png", delete=False) as temp_image:
            temp_image.write(bytes(case["image_data"]))
            temp_path = Path(temp_image.name)
        result = VLMRouter().predict(
            model_name=model_name,
            image_path=str(temp_path),
            prompt=case["question"],
        )
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    manual_data.create_run(
        case_id=case_id,
        model_name=model_name,
        provider=result["provider"],
        raw_response=result["raw_response"],
        latency_ms=result["latency_ms"],
        error=result["error"],
    )
    if result["error"]:
        messages.error(request, "The model call failed; its error was saved with this run.")
        return False
    return True


def _playground_url(case_id: int | None = None) -> str:
    url = reverse("benchmark:playground")
    return f"{url}?case={case_id}" if case_id is not None else url


def playground(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        action = request.POST.get("action", "")
        case_id: int | None = None
        try:
            if action in {"save_new", "run_new"}:
                question = request.POST.get("question", "").strip()
                expected = request.POST.get("expected_answer", "").strip() or None
                if not question:
                    raise ValueError("Enter a question for the image.")
                if len(question) > 4000 or (expected and len(expected) > 2000):
                    raise ValueError("The question or expected answer is too long.")

                upload = request.FILES.get("image")
                source_task = request.POST.get("source_task_id", "").strip()
                if bool(upload) == bool(source_task):
                    raise ValueError("Choose one existing dataset image or upload one image.")
                source_task_id = None if upload else int(source_task)
                image_name, image_bytes = (
                    _normalize_playground_upload(upload) if upload
                    else _dataset_case_image(source_task_id)
                )
                case_id = manual_data.create_case(image_name, image_bytes, question, expected, source_task_id)
                if action == "run_new":
                    if not _run_playground_case(request, case_id, request.POST.get("model_name", "")):
                        return redirect(_playground_url(case_id))
                    messages.success(request, "Model response saved. Review it below.")
                else:
                    messages.success(request, "Playground case saved.")
                return redirect(_playground_url(case_id))

            case_id = int(request.POST.get("case_id", ""))
            if action == "run":
                if not _run_playground_case(request, case_id, request.POST.get("model_name", "")):
                    return redirect(_playground_url(case_id))
                messages.success(request, "Model response saved. Review it below.")
            elif action == "review":
                status = request.POST.get("review_status", "")
                answer = request.POST.get("reviewed_answer", "").strip() or None
                notes = request.POST.get("review_notes", "").strip() or None
                if (answer and len(answer) > 2000) or (notes and len(notes) > 4000):
                    raise ValueError("The review answer or notes are too long.")
                if not manual_data.save_review(
                    case_id, int(request.POST.get("run_id", "")), status, answer, notes
                ):
                    raise ValueError("That response could not be found for this case.")
                messages.success(request, "Manual review saved.")
            else:
                raise ValueError("Unknown Playground action.")
            return redirect(_playground_url(case_id))
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(_playground_url(case_id))
        except Exception:  # noqa: BLE001
            log.exception("Playground action failed")
            messages.error(request, "The Playground action failed. Check the server log for details.")
            return redirect(_playground_url(case_id))

    try:
        tasks = data.load_tasks()
        cases = manual_data.list_cases()
        try:
            case_id = int(request.GET.get("case", ""))
        except ValueError:
            case_id = None
        if case_id is None and cases:
            case_id = int(cases[0]["case_id"])
        selected_case = manual_data.get_case(case_id) if case_id is not None else None
        runs = manual_data.list_runs(case_id) if selected_case else []
        filters = data.Filters.from_request(request.GET)
        image_tasks = [
            {"task_id": int(row.task_id), "label": f"#{int(row.task_id)} · {row.domain} · {row.difficulty} · {row.chart_type}"}
            for row in tasks.itertuples(index=False)
        ] if not tasks.empty else []
        ctx = {
            "page": "playground", "filters": filters, "qs": filters.querystring(),
            "domains": data.DOMAINS, "difficulties": data.DIFF_ORDER,
            "chart_types": data.chart_types(tasks), "cases": cases,
            "selected_case": selected_case, "runs": runs, "image_tasks": image_tasks,
            "model_choices": DEFAULT_RECOMMENDED_MODELS,
        }
        return render(request, "benchmark/playground.html", ctx)
    except Exception as exc:  # noqa: BLE001
        return _db_error(request, exc)


def playground_image(request: HttpRequest, case_id: int) -> HttpResponse:
    try:
        image = manual_data.get_case_image(case_id)
    except Exception as exc:  # noqa: BLE001
        raise Http404("Playground database unavailable") from exc
    if not image:
        raise Http404("Unknown Playground case")
    response = HttpResponse(bytes(image["image_data"]), content_type=image["image_mime_type"])
    response["Content-Disposition"] = content_disposition_header(False, image["image_name"])
    response["X-Content-Type-Options"] = "nosniff"
    return response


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
