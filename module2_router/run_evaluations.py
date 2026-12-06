"""Batch VLM evaluation runner that evaluates visual tasks and saves raw results to PostgreSQL."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Optional

# Ensure project root is importable when executed directly as a script
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db_utils import execute_query  # noqa: E402
from module2_router.model_clients import RECOMMENDED_FREE_MODELS, VLMRouter  # noqa: E402

# Recommended multi-provider free benchmark lineup.
DEFAULT_RECOMMENDED_MODELS: list[str] = [
    "gemini-3.1-flash-lite",
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/qwen/qwen3.8-27b",
    "@cf/mistralai/mistral-small-3.1-24b-instruct",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
]

UPSERT_EVAL_SQL = """
INSERT INTO model_evaluations (
    task_id,
    model_name,
    provider,
    raw_response,
    parsed_answer,
    is_correct,
    error_type,
    latency_ms,
    evaluated_at
)
VALUES (%s, %s, %s, %s, NULL, %s, %s, %s, CURRENT_TIMESTAMP)
ON CONFLICT (task_id, model_name) DO UPDATE SET
    provider = EXCLUDED.provider,
    raw_response = EXCLUDED.raw_response,
    parsed_answer = NULL,
    is_correct = EXCLUDED.is_correct,
    error_type = EXCLUDED.error_type,
    latency_ms = EXCLUDED.latency_ms,
    evaluated_at = CURRENT_TIMESTAMP;
"""


def fetch_visual_tasks(
    limit: Optional[int] = None,
    task_ids: Optional[list[int]] = None,
    domain: Optional[str] = None,
    difficulty: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Load visual reasoning tasks ordered by task_id from PostgreSQL."""
    clauses: list[str] = []
    params: list[Any] = []

    if task_ids:
        clauses.append("task_id = ANY(%s)")
        params.append(task_ids)
    if domain:
        clauses.append("domain = %s")
        params.append(domain)
    if difficulty:
        clauses.append("difficulty = %s")
        params.append(difficulty)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit_sql = ""
    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit must be a positive integer.")
        limit_sql = "LIMIT %s"
        params.append(limit)

    query = f"""
        SELECT task_id, domain, chart_type, difficulty, image_path, question
        FROM visual_tasks
        {where_sql}
        ORDER BY task_id ASC
        {limit_sql};
    """
    rows = execute_query(query, tuple(params) if params else None, fetch=True, as_dict=True)
    return rows or []


def fetch_existing_evaluations(model_names: list[str]) -> dict[tuple[int, str], Optional[str]]:
    """Return existing `(task_id, model_name) -> error_type` pairs in model_evaluations."""
    if not model_names:
        return {}
    rows = execute_query(
        """
        SELECT task_id, model_name, error_type
        FROM model_evaluations
        WHERE model_name = ANY(%s);
        """,
        (model_names,),
        fetch=True,
    )
    return {(int(r[0]), str(r[1])): r[2] for r in (rows or [])}


def save_evaluation_result(
    task_id: int,
    model_name: str,
    provider: str,
    raw_response: str,
    latency_ms: int,
    error: Optional[str],
) -> None:
    """Upsert a single model evaluation record into PostgreSQL."""
    if error is None:
        stored_response = raw_response
        is_correct = None
        error_type = None
    else:
        stored_response = error
        is_correct = False
        error_type = "api_error"

    execute_query(
        UPSERT_EVAL_SQL,
        (
            task_id,
            model_name,
            provider,
            stored_response,
            is_correct,
            error_type,
            latency_ms,
        ),
    )


def print_available_models() -> None:
    """Display configured provider credentials and verified free vision models."""
    configured = VLMRouter.configured_providers()
    print("\n=== Configured Providers (.env) ===")
    for provider, is_ready in configured.items():
        status = "READY" if is_ready else "NOT CONFIGURED"
        print(f"  - {provider:<12} [{status}]")

    print("\n=== Verified Free Vision Models by Provider ===")
    for provider, models in RECOMMENDED_FREE_MODELS.items():
        tag = "ready" if configured.get(provider) else "needs key"
        print(f"\n[{provider}] ({tag}):")
        for m in models:
            print(f"  - {m}")

    print("\nRecommended diverse benchmark command:")
    ready_defaults = [
        m for m in DEFAULT_RECOMMENDED_MODELS
        if configured.get(VLMRouter.parse_model_target(m)[0], False)
    ]
    sample = ready_defaults or DEFAULT_RECOMMENDED_MODELS[:3]
    print("  python module2_router/run_evaluations.py --models " + " ".join(sample))
    print()


def run_benchmark(
    models: list[str],
    limit: Optional[int] = None,
    delay: float = 1.5,
    force: bool = False,
    retry_errors: bool = False,
    task_ids: Optional[list[int]] = None,
    domain: Optional[str] = None,
    difficulty: Optional[str] = None,
    timeout: float = 90.0,
    max_tokens: int = 8192,
) -> dict[str, dict[str, Any]]:
    """Run VLM evaluations across all requested models and tasks."""
    tasks = fetch_visual_tasks(limit=limit, task_ids=task_ids, domain=domain, difficulty=difficulty)
    if not tasks:
        print(
            "[run_evaluations] No rows found in visual_tasks. "
            "Run module1_generator/migrate_latest.py first.",
            flush=True,
        )
        return {}

    clean_models = [m.strip() for m in models if m.strip()]
    existing_map = fetch_existing_evaluations(clean_models)
    router = VLMRouter(timeout_seconds=timeout, max_tokens=max_tokens)

    total_tasks = len(tasks)
    stats: dict[str, dict[str, Any]] = {}

    print(
        f"[run_evaluations] Loaded {total_tasks} task(s) | "
        f"Models ({len(clean_models)}): {', '.join(clean_models)} | "
        f"delay={delay}s | force={force}",
        flush=True,
    )

    for model_name in clean_models:
        provider, _ = router.parse_model_target(model_name)
        print(f"\n--- Evaluating Model: {model_name} (provider: {provider}) ---", flush=True)
        model_stat = {"saved": 0, "skipped": 0, "api_errors": 0, "latencies": []}

        for idx, task in enumerate(tasks, start=1):
            task_id = int(task["task_id"])
            key = (task_id, model_name)

            if not force and key in existing_map:
                existing_err = existing_map[key]
                if not (retry_errors and existing_err == "api_error"):
                    model_stat["skipped"] += 1
                    print(
                        f"[{idx}/{total_tasks}] Model: {model_name} | Task #{task_id} | "
                        "Skipped (already evaluated)",
                        flush=True,
                    )
                    continue

            result = router.predict(
                model_name=model_name,
                image_path=str(task["image_path"]),
                prompt=str(task["question"]),
            )

            save_evaluation_result(
                task_id=task_id,
                model_name=model_name,
                provider=result["provider"],
                raw_response=result["raw_response"],
                latency_ms=result["latency_ms"],
                error=result["error"],
            )

            if result["error"] is None:
                model_stat["saved"] += 1
                model_stat["latencies"].append(result["latency_ms"])
                print(
                    f"[{idx}/{total_tasks}] Model: {model_name} | Task #{task_id} | "
                    f"{result['latency_ms']}ms | Saved",
                    flush=True,
                )
            else:
                model_stat["api_errors"] += 1
                short_err = result["error"].replace("\n", " ")[:120]
                print(
                    f"[{idx}/{total_tasks}] Model: {model_name} | Task #{task_id} | "
                    f"{result['latency_ms']}ms | API_ERROR: {short_err}",
                    flush=True,
                )

            if delay > 0 and idx < total_tasks:
                time.sleep(delay)

        avg_lat = (
            int(sum(model_stat["latencies"]) / len(model_stat["latencies"]))
            if model_stat["latencies"]
            else 0
        )
        stats[model_name] = {
            "provider": provider,
            "saved": model_stat["saved"],
            "skipped": model_stat["skipped"],
            "api_errors": model_stat["api_errors"],
            "avg_latency_ms": avg_lat,
        }

    print("\n=== Evaluation Summary ===", flush=True)
    for model_name, s in stats.items():
        print(
            f"  {model_name:<45} | provider={s['provider']:<10} | "
            f"saved={s['saved']:<2} | skipped={s['skipped']:<2} | "
            f"errors={s['api_errors']:<2} | avg_latency={s['avg_latency_ms']}ms",
            flush=True,
        )

    return stats


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the VLM evaluation runner."""
    parser = argparse.ArgumentParser(
        description="Run multi-model VLM evaluations on Visual Task Factory tasks."
    )
    parser.add_argument(
        "--models",
        nargs="+",
        help="Space-separated list of VLM model identifiers to benchmark.",
    )
    parser.add_argument(
        "--recommended",
        action="store_true",
        help="Run the curated multi-provider free vision model suite for configured API keys.",
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List configured providers and verified free vision models, then exit.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate only the first N tasks (ordered by task_id).",
    )
    parser.add_argument(
        "--task-ids",
        nargs="+",
        type=int,
        default=None,
        help="Optional specific task_id values to evaluate.",
    )
    parser.add_argument(
        "--domain",
        choices=["sales", "inventory", "support", "clock"],
        help="Evaluate only tasks in this domain (for example, clock).",
    )
    parser.add_argument(
        "--difficulty",
        choices=["easy", "medium", "hard"],
        help="Evaluate only tasks at this difficulty.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.5,
        help="Delay in seconds between live API calls (default: 1.5).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-run evaluations even if (task_id, model_name) already exists.",
    )
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="Re-run only rows previously recorded with error_type='api_error'.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=90.0,
        help="Per-request API timeout in seconds (default: 90.0).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=8192,
        help="Max completion tokens for OpenAI-compatible/Groq models (default: 8192).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.list_models:
        print_available_models()
        return

    models = args.models or []
    if args.recommended:
        configured = VLMRouter.configured_providers()
        models = [
            m for m in DEFAULT_RECOMMENDED_MODELS
            if configured.get(VLMRouter.parse_model_target(m)[0], False)
        ]
        if not models:
            raise SystemExit(
                "No configured provider keys found in .env for the recommended model suite."
            )

    if not models:
        print_available_models()
        raise SystemExit("Error: pass --models <m1> <m2> ... or --recommended.")

    run_benchmark(
        models=models,
        limit=args.limit,
        delay=args.delay,
        force=args.force,
        retry_errors=args.retry_errors,
        task_ids=args.task_ids,
        domain=args.domain,
        difficulty=args.difficulty,
        timeout=args.timeout,
        max_tokens=args.max_tokens,
    )


if __name__ == "__main__":
    main()
