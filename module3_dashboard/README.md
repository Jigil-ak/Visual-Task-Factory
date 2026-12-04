# Module 3 — Verifier & Django Dashboard

## Verifier
`verifier.py` parses each model's raw JSON answer and checks it against the ground truth.
The check depends on the task: `exact`, `boolean` or `numeric` (numeric allows a tolerance).
It writes `parsed_answer`, `is_correct` and `error_type` back to `model_evaluations`.

    python module3_dashboard/verifier.py

## Dashboard (Django)
Run from the project root. The dashboard reads `DATABASE_URL` from `.env`.
Django keeps no database of its own, so there are no migrations to run.

    pip install -r requirements.txt
    python module3_dashboard/web/manage.py runserver

Open http://127.0.0.1:8000/

| Page | What it shows |
|---|---|
| `/` Overview | Headline numbers, accuracy leaderboard, accuracy by difficulty, error types, latency, accuracy by domain |
| `/matrix/` | ✅/❌ for every task × model, with a total-score row |
| `/inspector/` | Chart image, question, ground truth, metadata and every model's answer for one task |

Filters (domain / difficulty / chart type) and the **⚡ Run Verifier Now** button are in the sidebar.

For a deployment, set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0` and `DJANGO_ALLOWED_HOSTS`.
