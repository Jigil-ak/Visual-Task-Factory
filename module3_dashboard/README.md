# Module 3 — Verifier and Django Dashboard

## Verifier

`verifier.py` parses each model's raw JSON answer and checks it against the task's ground truth. The check depends on the task type: `exact`, `boolean`, or `numeric` (with a configurable tolerance). It writes `parsed_answer`, `is_correct`, and `error_type` to `model_evaluations`.

Run it from the project root:

```powershell
python module3_dashboard/verifier.py
```

## Local dashboard

The Django dashboard reads `DATABASE_URL` from `.env` and queries the shared benchmark database. It has no separate Django database; use the Module 1 migration script to apply the current schema and task dataset.

```powershell
pip install -r requirements.txt
python module3_dashboard/web/manage.py runserver
```

Open <http://127.0.0.1:8000/>.

| Page | What it shows |
|---|---|
| `/` Overview | Task/model counts, verified answer accuracy, provider success, latency, outcome and chart-type charts, and a per-model scorecard |
| `/matrix/` | Every filtered task against each model, with distinct correct, wrong-answer, parse-failure, type-mismatch, API-error, unverified, and not-evaluated states |
| `/inspector/` | Task chart, question, ground truth, metadata, and each model's answer and result state |
| `/playground/` | Choose or upload an image, ask a model a question, and save a manual review separately from benchmark scores |

The sidebar filters by domain, difficulty, and chart type. **Run Verifier Now** scores all non-API-error responses in the database, regardless of the current page filters.

### Score definitions

- **Answer accuracy** = correct verifier-scored responses divided by verifier-scored responses. Wrong answers, parse failures, and type mismatches count as incorrect.
- **Provider success** = requests without an API error divided by all evaluation records. This does not measure answer correctness.
- **Task coverage** = distinct tasks attempted by a model divided by the filtered task count.
- **Scorecard rank** prioritizes task coverage, then fewer API errors, then verified answer accuracy; partial runs cannot lead solely from a small perfect sample.
- API errors and responses that still need verification are shown separately and are excluded from answer accuracy. Successful-call latency excludes API errors.

After pulling updates, run `python module1_generator/migrate_latest.py` to apply the current schema and register the 36 business-chart and 24 clock tasks. The script is safe to rerun and does not run model APIs or alter existing evaluations. Evaluation runs can be filtered by `--domain clock` and `--difficulty easy|medium|hard`; after evaluating, run `python module3_dashboard/verifier.py`.

The Playground stores uploaded images in PostgreSQL, making saved cases available to colleagues using the same database. Images are limited to PNG, JPEG, or WebP uploads under 10 MB and are normalized to PNG. Running a model is an explicit action and calls the selected provider; the resulting review is stored in `manual_runs`, not `model_evaluations`.

For deployment, set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, and `DJANGO_ALLOWED_HOSTS` in the environment.
