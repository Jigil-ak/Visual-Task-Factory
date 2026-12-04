"""Deterministic verifier for Visual Task Factory model evaluations.

Reads model_evaluations JOIN visual_tasks (skipping api_error rows), parses the
model's JSON answer, verifies it against ground truth, and writes back
parsed_answer / is_correct / error_type.

Usage:
    python module3_dashboard/verifier.py
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from psycopg2.extras import execute_batch  # noqa: E402

from db.db_utils import db_connection, execute_query  # noqa: E402

_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)\s*```", re.DOTALL)
_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
_TRUE = {"true", "yes", "1", "y", "t"}
_FALSE = {"false", "no", "0", "n", "f"}


class ParseFailure(Exception):
    """Raised when a raw response has no usable {"answer": ...} JSON."""


class TypeMismatch(Exception):
    """Raised when an answer cannot be coerced to the verifier's type."""


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _try_load(text: str) -> Optional[dict]:
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def parse_response(raw: Optional[str]) -> str:
    """Extract the "answer" value from a raw model response as a string.

    Raises ParseFailure if no JSON object with an "answer" key can be found.
    """
    if raw is None or not str(raw).strip():
        raise ParseFailure("empty response")
    text = str(raw).strip()

    candidates: list[str] = [text]
    candidates += [m.group(1) for m in _FENCE_RE.finditer(text)]
    stripped = re.sub(r"```(?:json|JSON)?", "", text).replace("```", "").strip()
    candidates.append(stripped)
    match = _OBJECT_RE.search(stripped)
    if match:
        candidates.append(match.group(0))

    for cand in candidates:
        obj = _try_load(cand)
        if obj is not None and "answer" in obj:
            return _answer_to_str(obj["answer"])
    raise ParseFailure("no JSON object with 'answer' key")


def _answer_to_str(value: Any) -> str:
    if value is None:
        raise ParseFailure("answer is null")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value).strip()


# --------------------------------------------------------------------------- #
# Verification
# --------------------------------------------------------------------------- #
def _to_bool(value: str) -> bool:
    v = str(value).strip().lower().strip(".!\"'")
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise TypeMismatch(f"not a boolean: {value!r}")


def _to_float(value: Any) -> float:
    cleaned = re.sub(r"[\s$,%€£₹]", "", str(value))
    try:
        return float(cleaned)
    except ValueError as exc:
        raise TypeMismatch(f"not numeric: {value!r}") from exc


def verify_answer(parsed: str, ground_truth: str, verifier_type: str,
                  tolerance: Any = 0.02) -> bool:
    """Return True if parsed matches ground_truth. May raise TypeMismatch."""
    vtype = (verifier_type or "exact").strip().lower()
    if vtype == "boolean":
        return _to_bool(parsed) == _to_bool(ground_truth)
    if vtype == "numeric":
        pred, gt = _to_float(parsed), _to_float(ground_truth)
        tol = float(tolerance) if tolerance is not None else 0.02
        return abs(pred - gt) <= max(abs(gt) * tol, 1e-6)
    return str(parsed).strip().lower() == str(ground_truth).strip().lower()


def evaluate_row(raw: Optional[str], ground_truth: str, verifier_type: str,
                 tolerance: Any) -> tuple[Optional[str], bool, str]:
    """Return (parsed_answer, is_correct, error_type) for one evaluation."""
    try:
        parsed = parse_response(raw)
    except ParseFailure:
        return None, False, "parse_failure"
    try:
        ok = verify_answer(parsed, ground_truth, verifier_type, tolerance)
    except TypeMismatch:
        return parsed, False, "type_mismatch"
    return parsed, ok, "none" if ok else "wrong_answer"


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
_FETCH_SQL = """
    SELECT e.eval_id, e.model_name, e.raw_response,
           t.ground_truth, t.verifier_type, t.tolerance
    FROM model_evaluations e
    JOIN visual_tasks t ON t.task_id = e.task_id
    WHERE e.error_type IS DISTINCT FROM 'api_error'
    ORDER BY e.eval_id
"""

_UPDATE_SQL = """
    UPDATE model_evaluations
    SET parsed_answer = %s, is_correct = %s, error_type = %s
    WHERE eval_id = %s
"""


def run_verification() -> dict:
    """Verify all non-api_error evaluations and persist results.

    Returns summary stats: total, correct, accuracy_pct, error_counts, per_model.
    """
    rows = execute_query(_FETCH_SQL, fetch=True, as_dict=True) or []
    updates: list[tuple] = []
    errors: Counter = Counter()
    per_model: dict[str, dict[str, int]] = {}

    for r in rows:
        parsed, ok, err = evaluate_row(r["raw_response"], r["ground_truth"],
                                       r["verifier_type"], r["tolerance"])
        updates.append((parsed, ok, err, r["eval_id"]))
        errors[err] += 1
        m = per_model.setdefault(r["model_name"], {"total": 0, "correct": 0})
        m["total"] += 1
        m["correct"] += int(ok)

    if updates:
        with db_connection() as conn:
            with conn.cursor() as cur:
                execute_batch(cur, _UPDATE_SQL, updates, page_size=500)

    total = len(updates)
    correct = errors.get("none", 0)
    return {
        "total": total,
        "correct": correct,
        "accuracy_pct": round(100 * correct / total, 2) if total else 0.0,
        "error_counts": dict(errors),
        "per_model": {
            k: {**v, "accuracy_pct": round(100 * v["correct"] / v["total"], 2)}
            for k, v in sorted(per_model.items())
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_verification(), indent=2))
