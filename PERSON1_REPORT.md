# Person 1 Delivery Report — Data Engineering & Visual Task Factory

**Role:** Person 1 (Data Engineer & Visual Task Generator)  
**Project:** Visual Task Factory (Multimodal AI Evaluation Benchmark)  
**Target Database:** PostgreSQL 18 (`visual_task_factory`)  
**Seed:** `42`

---

## 1. Summary of Completed Work

Implemented the foundational database layer, synthetic enterprise dataset generator (**Apex Retail Corp**), and programmatic visual chart + ground truth factory:

1. **Project & Environment Configuration**
   - `requirements.txt` — Shared dependencies for all 3 modules (`psycopg2-binary`, `python-dotenv`, `pandas`, `numpy`, `faker`, `matplotlib`, `seaborn`, `Pillow`, `google-genai`, `groq`, `openai`, `streamlit`, `plotly`, `tenacity`).
   - `.gitignore` — Excludes `.env`, `venv/`, `.venv/`, `__pycache__/`, and OS/cache artifacts.
   - `.env.example` — Environment template (`DATABASE_URL`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `IMAGES_DIR=dataset/images`).

2. **Database Schema & Shared Utilities (`db/`)**
   - `db/schema.sql` — Exact 5-table PostgreSQL schema (`sales_orders`, `inventory_stock`, `support_tickets`, `visual_tasks`, `model_evaluations`) plus indexes (`idx_tasks_domain_diff`, `idx_evals_model`, `idx_evals_task`).
   - `db/db_utils.py` — Shared connection and query helpers (`get_database_url`, `get_connection`, `db_connection`, `execute_query`, `execute_batch_values`, `fetch_dataframe`, `execute_sql_file`) used across Modules 1, 2, and 3.

3. **Module 1 Pipeline (`module1_generator/`)**
   - `module1_generator/init_db.py` — Automatically creates the target database if missing (`ensure_database_exists`), applies `db/schema.sql`, and verifies all 5 required tables exist in `information_schema.tables`.
   - `module1_generator/seed_business_data.py` — Deterministically seeds non-uniform synthetic data (`--seed 42`, idempotent by default, `--reset` to truncate and re-seed):
     - `sales_orders`: **600 rows** spanning 12 months (`2025-05` to `2026-04`), 4 regions (`North`, `South`, `East`, `West`), and 5 categories (`Electronics`, `Furniture`, `Apparel`, `Home`, `Sports`).
     - `inventory_stock`: **120 rows** across 3 warehouses (`WH-Alpha`, `WH-Beta`, `WH-Gamma`), including ~30% SKUs below `reorder_point`.
     - `support_tickets`: **400 rows** across 4 departments (`Billing`, `Technical`, `Shipping`, `Returns`) and 4 priority levels (`Low`, `Medium`, `High`, `Critical`).
   - `module1_generator/generate_tasks.py` — Executes live SQL queries, renders **18 diverse charts** (`bar`, `pie`, `line`, `grouped_bar`) at **150 DPI** into `dataset/images/`, computes deterministic `ground_truth` directly from the plotted Pandas DataFrames, stores plotted labels/values/SQL/seed in `metadata_json`, and enforces the strict JSON prompt suffix on every task. Idempotent by default; supports `--clear` and `--seed`.

---

## 2. Verified Database State

Verified directly against local PostgreSQL 18.1 (`visual_task_factory`):

| Table | Verified Row Count | Purpose |
| :--- | :---: | :--- |
| `sales_orders` | 600 | Synthetic Apex Retail Corp sales records |
| `inventory_stock` | 120 | Warehouse SKU levels & reorder thresholds |
| `support_tickets` | 400 | Customer support tickets, resolution times & CSAT |
| `visual_tasks` | 18 | Generated chart tasks, questions & ground truth |
| `model_evaluations` | 0 | Awaiting Person 2 (`module2_router/`) runs |

---

## 3. Generated Visual Tasks Inventory (18 Tasks)

| `task_id` | Domain | Difficulty | Chart Type | Verifier | Tolerance | Ground Truth | Image Path |
| :---: | :--- | :--- | :--- | :--- | :---: | :--- | :--- |
| 1 | `sales` | `easy` | `bar` | `exact` | 0.0200 | `North` | `dataset/images/sales_bar_easy_001.png` |
| 2 | `sales` | `easy` | `pie` | `exact` | 0.0200 | `Sports` | `dataset/images/sales_pie_easy_002.png` |
| 3 | `sales` | `medium` | `line` | `exact` | 0.0200 | `2026-01` | `dataset/images/sales_line_medium_001.png` |
| 4 | `sales` | `medium` | `grouped_bar` | `boolean` | 0.0200 | `false` | `dataset/images/sales_grouped_bar_medium_002.png` |
| 5 | `sales` | `hard` | `bar` | `numeric` | 0.0500 | `60195.79` | `dataset/images/sales_bar_hard_001.png` |
| 6 | `sales` | `hard` | `line` | `numeric` | 0.0500 | `195729.77` | `dataset/images/sales_line_hard_002.png` |
| 7 | `inventory` | `easy` | `bar` | `exact` | 0.0200 | `WH-Alpha` | `dataset/images/inventory_bar_easy_001.png` |
| 8 | `inventory` | `easy` | `pie` | `exact` | 0.0200 | `Sports` | `dataset/images/inventory_pie_easy_002.png` |
| 9 | `inventory` | `medium` | `grouped_bar` | `exact` | 0.0200 | `Home` | `dataset/images/inventory_grouped_bar_medium_001.png` |
| 10 | `inventory` | `medium` | `grouped_bar` | `boolean` | 0.0200 | `false` | `dataset/images/inventory_grouped_bar_medium_002.png` |
| 11 | `inventory` | `hard` | `bar` | `numeric` | 0.0500 | `136704.25` | `dataset/images/inventory_bar_hard_001.png` |
| 12 | `inventory` | `hard` | `bar` | `numeric` | 0.0500 | `43` | `dataset/images/inventory_bar_hard_002.png` |
| 13 | `support` | `easy` | `bar` | `exact` | 0.0200 | `Technical` | `dataset/images/support_bar_easy_001.png` |
| 14 | `support` | `easy` | `pie` | `exact` | 0.0200 | `Critical` | `dataset/images/support_pie_easy_002.png` |
| 15 | `support` | `medium` | `grouped_bar` | `boolean` | 0.0200 | `true` | `dataset/images/support_grouped_bar_medium_001.png` |
| 16 | `support` | `medium` | `line` | `exact` | 0.0200 | `2026-03` | `dataset/images/support_line_medium_002.png` |
| 17 | `support` | `hard` | `bar` | `numeric` | 0.0500 | `112` | `dataset/images/support_bar_hard_001.png` |
| 18 | `support` | `hard` | `bar` | `numeric` | 0.0500 | `16.68` | `dataset/images/support_bar_hard_002.png` |

---

## 4. Reproduction Commands (Windows PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Update DATABASE_URL (and API keys) in .env

python module1_generator/init_db.py
python module1_generator/seed_business_data.py --seed 42
python module1_generator/generate_tasks.py --seed 42
```

---

## 5. Handoff Notes for Person 2 & Person 3

- **Person 2 (`module2_router/`)**: Read tasks from `visual_tasks` via `db/db_utils.py`, load chart images from `image_path` (POSIX relative paths under `dataset/images/`), send `question` + image to VLMs, and upsert results into `model_evaluations` with `is_correct = NULL` and `error_type = NULL` on API success (or `'api_error'` on failure).
- **Person 3 (`module3_dashboard/`)**: Verify non-`api_error` rows in `model_evaluations` against `visual_tasks.ground_truth`, `verifier_type`, and `tolerance` (note: Hard numeric tasks use `tolerance = 0.05` due to gridless visual estimation without bar labels), then surface metrics and failure inspection in Streamlit.
