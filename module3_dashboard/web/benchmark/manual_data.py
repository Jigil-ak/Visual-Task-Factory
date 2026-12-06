"""Persistence helpers for Playground cases, model runs, and human reviews."""

from __future__ import annotations

from typing import Any, Optional

from db.db_utils import execute_query


def list_cases(limit: int = 50) -> list[dict[str, Any]]:
    return execute_query(
        """
        SELECT case_id, source_task_id, image_name, question, expected_answer, created_at
        FROM manual_cases ORDER BY created_at DESC, case_id DESC LIMIT %s
        """,
        (limit,), fetch=True, as_dict=True,
    ) or []


def get_case(case_id: int) -> Optional[dict[str, Any]]:
    rows = execute_query(
        """
        SELECT case_id, source_task_id, image_name, image_mime_type, question, expected_answer, created_at
        FROM manual_cases WHERE case_id = %s
        """,
        (case_id,), fetch=True, as_dict=True,
    ) or []
    return rows[0] if rows else None


def get_case_image(case_id: int) -> Optional[dict[str, Any]]:
    rows = execute_query(
        "SELECT image_name, image_mime_type, image_data FROM manual_cases WHERE case_id = %s",
        (case_id,), fetch=True, as_dict=True,
    ) or []
    return rows[0] if rows else None


def get_case_for_run(case_id: int) -> Optional[dict[str, Any]]:
    rows = execute_query(
        """
        SELECT case_id, image_name, image_mime_type, image_data, question
        FROM manual_cases WHERE case_id = %s
        """,
        (case_id,), fetch=True, as_dict=True,
    ) or []
    return rows[0] if rows else None


def create_case(image_name: str, image_data: bytes, question: str,
                expected_answer: Optional[str], source_task_id: Optional[int] = None) -> int:
    rows = execute_query(
        """
        INSERT INTO manual_cases (source_task_id, image_name, image_mime_type, image_data, question, expected_answer)
        VALUES (%s, %s, 'image/png', %s, %s, %s)
        RETURNING case_id
        """,
        (source_task_id, image_name, image_data, question, expected_answer), fetch=True, as_dict=True,
    ) or []
    if not rows:
        raise RuntimeError("Could not save the Playground case.")
    return int(rows[0]["case_id"])


def list_runs(case_id: int) -> list[dict[str, Any]]:
    return execute_query(
        """
        SELECT run_id, case_id, model_name, provider, raw_response, latency_ms,
               error, review_status, reviewed_answer, review_notes, created_at, reviewed_at
        FROM manual_runs WHERE case_id = %s ORDER BY created_at DESC, run_id DESC
        """,
        (case_id,), fetch=True, as_dict=True,
    ) or []


def create_run(case_id: int, model_name: str, provider: str,
               raw_response: str, latency_ms: Optional[int], error: Optional[str]) -> int:
    review_status = "error" if error else "needs_review"
    rows = execute_query(
        """
        INSERT INTO manual_runs (case_id, model_name, provider, raw_response, latency_ms, error, review_status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING run_id
        """,
        (case_id, model_name, provider, raw_response, latency_ms, error, review_status),
        fetch=True, as_dict=True,
    ) or []
    if not rows:
        raise RuntimeError("Could not save the Playground model response.")
    return int(rows[0]["run_id"])


def save_review(case_id: int, run_id: int, status: str,
                reviewed_answer: Optional[str], notes: Optional[str]) -> bool:
    if status not in {"correct", "incorrect", "needs_review"}:
        raise ValueError("Invalid manual review status.")
    rows = execute_query(
        """
        UPDATE manual_runs
        SET review_status = %s, reviewed_answer = %s, review_notes = %s,
            reviewed_at = CASE WHEN %s = 'needs_review' THEN NULL ELSE CURRENT_TIMESTAMP END
        WHERE case_id = %s AND run_id = %s
        RETURNING run_id
        """,
        (status, reviewed_answer, notes, status, case_id, run_id),
        fetch=True, as_dict=True,
    ) or []
    return bool(rows)
