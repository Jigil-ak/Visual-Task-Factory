# Visual Task Factory

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Django 5+](https://img.shields.io/badge/Django-5%2B-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

**Visual Task Factory** is an end-to-end automated multimodal AI benchmarking platform that evaluates how accurately Vision-Language Models (VLMs) interpret business charts, analog clocks, visual encodings, and quantitative relationships.

Instead of relying on static public benchmarks vulnerable to memorization and OCR shortcuts, the platform synthesizes relational enterprise data (**Apex Retail Corp**) and geometric analog clocks in PostgreSQL, computes 100% deterministic ground-truth answers *before* rendering images, routes prompts across six VLM providers with strict JSON enforcement, verifies every response deterministically, and visualizes diagnostics in an interactive **Django + Plotly** dashboard paired with a shared **Manual Review Playground**.

[Why Visual Task Factory?](#why-visual-task-factory) · [Architecture](#architecture) · [Sample Tasks](#sample-generated-tasks) · [Benchmark Results](#benchmark-results-snapshot) · [Quickstart](#quickstart) · [Task Taxonomy](#dataset--task-taxonomy) · [VLM Router](#multi-provider-vlm-router-module2_router) · [Dashboard & Playground](#dashboard-scoring--playground-module3_dashboard) · [Schema](#database-schema-dbschemasql)

---

## Why Visual Task Factory?

- **Zero Training-Data Contamination**: Data and visuals are synthesized on demand from seeded relational tables (`seed=42`) and geometric Pillow coordinates rather than pulled from memorized public datasets.
- **Anti-Shortcut Visual Stress Design**:
  - **Easy** charts include gridlines, distinct palettes, and value labels (`exact` answers).
  - **Medium** charts introduce rotated axes, multi-series lines, grouped bars, and numeral-free clock dials.
  - **Hard** tasks strip gridlines and value labels using monochrome palettes (`±5%` visual estimation tolerance) or pair two numeral-free analog clocks to compute elapsed minutes (`0%` tolerance).
- **Fair, Transparent Scoring**: Enforces `{"answer": "<your_answer>"}` JSON output, normalizes currency/percentage formatting, counts parse and type failures as incorrect, and isolates transient `api_error` rate-limit failures under **Provider Success** rather than distorting **Answer Accuracy**.
- **Full-Stack Reproducibility**: One command (`migrate_latest.py`) builds the 7-table schema and 60-task benchmark, while a zero-ORM Django 5 + Plotly dashboard (`DATABASES = {}`) connects directly to PostgreSQL for evaluation inspection and shared human review.

---

## Architecture

```mermaid
flowchart LR
    subgraph M1["Module 1: Synthetic Data & Visual Task Generators"]
        Migrate["migrate_latest.py"] --> Init["init_db.py (7 tables)"]
        Init --> Seed["seed_business_data.py (1,120 rows)"]
        Seed --> Gen1["generate_tasks.py (18 base charts)"]
        Seed --> Gen2["generate_advanced_tasks.py (18 advanced charts)"]
        Init --> Gen3["generate_clock_tasks.py (24 clock tasks)"]
    end

    PG[("PostgreSQL: visual_task_factory")]
    IMG["dataset/images/*.png (60 images @ 150 DPI / Pillow)"]

    Gen1 --> PG
    Gen2 --> PG
    Gen3 --> PG
    Gen1 --> IMG
    Gen2 --> IMG
    Gen3 --> IMG

    subgraph M2["Module 2: Multi-Provider VLM Router"]
        Runner["run_evaluations.py (--domain / --difficulty)"] --> Router["VLMRouter (model_clients.py)"]
        Router --> Providers["Google | NVIDIA | Cloudflare | OpenRouter | Groq | Z.AI"]
    end

    PG --> Runner
    IMG --> Router
    Providers --> PG

    subgraph M3["Module 3: Verifier & Django Dashboard"]
        Verifier["verifier.py"] --> Web["Django 5 + Plotly App"]
        Web --> Views["Dashboard / | Evaluations /matrix/ | Inspector /inspector/ | Playground /playground/"]
    end

    PG <--> Verifier
    PG <--> Web
    IMG --> Web
    Router <--> Web
```

---

## Sample Generated Tasks

| Easy Chart (`exact`, gridlines + labels) | Medium Chart (`boolean`, grouped bar) | Hard Chart (`numeric ±5%`, monochrome) |
| :---: | :---: | :---: |
| ![Easy Sales Bar Chart](dataset/images/sales_bar_easy_001.png) | ![Medium Sales Grouped Bar Chart](dataset/images/sales_grouped_bar_medium_002.png) | ![Hard Sales Bar Chart](dataset/images/sales_bar_hard_001.png) |
| *Which region generated the highest total revenue?* (`North`) | *Did Electronics generate higher total profit than Furniture in every region?* (`false`) | *What is the approximate difference in total revenue between the highest and second-highest category?* (`60195.79`) |

| Easy Clock (`exact`, with numerals) | Hard Dual Clock (`numeric 0% tol`, elapsed minutes without numerals) |
| :---: | :---: |
| ![Easy Clock Task](dataset/images/clock_easy_001.png) | ![Hard Dual Clock Task](dataset/images/clock_hard_001.png) |
| *Read the time shown on the clock. Give your answer in 12-hour HH:MM format.* (`08:00`) | *The Start clock shows when an event began and the End clock shows when it finished. How many minutes elapsed?* (`75`) |

---

## Benchmark Results Snapshot

Recorded across **60 tasks**, **9 models**, and **540 live evaluations** (`476` verifier-scored responses, `64` upstream API errors, `0` unverified):

- **Verified Answer Accuracy**: **77.9%** (`371 / 476`) · **Provider Success**: **88.1%** (`476 / 540`)
- **Outcome Breakdown**: `none` (correct): `371` (`68.7%`) · `wrong_answer`: `91` (`16.9%`) · `api_error`: `64` (`11.9%`) · `parse_failure`: `12` (`2.2%`) · `type_mismatch`: `2` (`0.4%`)

### Model Scorecard (Ranked by Coverage -> Fewer API Errors -> Accuracy)

| # | Model | Provider | Attempted / Verified | Accuracy | API Errors | Median Latency | Status |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `minimaxai/minimax-m3.1-flash` | `nvidia` | `60 / 60` | **98.3%** | `0` | `11,960 ms` | Completed |
| 2 | `nvidia/nemotron-3.5-super-vl-120b-a12b` | `nvidia` | `60 / 60` | **85.0%** | `0` | `8,768 ms` | Completed |
| 3 | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | `nvidia` | `60 / 60` | **75.0%** | `0` | `9,571 ms` | Completed |
| 4 | `gemini-3.1-flash-lite` | `google` | `60 / 60` | **63.3%** | `0` | `2,020 ms` | Completed |
| 5 | `@cf/meta/llama-4-scout-17b-16e-instruct` | `cloudflare` | `60 / 60` | **40.0%** | `0` | `1,644 ms` | Completed |
| 6 | `@cf/qwen/qwen3.8-27b` | `cloudflare` | `60 / 54` | **98.1%** | `6` | `11,052 ms` | Completed |
| 7 | `nvidia/nemotron-3.5-super-vl:free` | `openrouter` | `60 / 54` | **85.2%** | `6` | `7,524 ms` | Completed |
| 8 | `@cf/mistralai/mistral-small-3.1-24b-instruct` | `cloudflare` | `60 / 36` | **66.7%** | `24` | `1,548 ms` | Completed |
| 9 | `gemini-3-flash-preview` | `google` | `60 / 32` | **96.9%** | `28` | `5,179 ms` | Completed |

### Key Empirical Finding: Business Charts vs. Analog Clocks

Comparing the four models with `60 / 60` verified coverage reveals how strongly many VLMs rely on text/OCR cues over pure spatial hand-angle perception:

| Model | Business Charts (`36` tasks) | Analog Clocks (`24` tasks) | Overall (`60` tasks) |
| :--- | :---: | :---: | :---: |
| `minimaxai/minimax-m3.1-flash` | `97.2%` (`35/36`) | **`100.0%` (`24/24`)** | `98.3%` |
| `nvidia/nemotron-3.5-super-vl-120b-a12b` | `94.4%` (`34/36`) | `70.8%` (`17/24`) | `85.0%` |
| `gemini-3.1-flash-lite` | `83.3%` (`30/36`) | `33.3%` (`8/24`) | `63.3%` |
| `@cf/meta/llama-4-scout-17b-16e-instruct` | `66.7%` (`24/36`) | **`0.0%` (`0/24`)** | `40.0%` |

---

## Project Structure

```text
Visual-Task-Factory/
├── .env.example                        # Environment template (DB URL & API keys)
├── .gitignore
├── LICENSE                             # Apache License 2.0
├── README.md
├── requirements.txt                    # Shared Python dependencies
├── dataset/
│   └── images/                         # 60 generated PNG tasks (36 charts + 24 clocks)
├── db/
│   ├── schema.sql                      # 7-table PostgreSQL schema & 5 indexes
│   └── db_utils.py                     # Shared psycopg2 connection & query helpers
├── docs/
│   ├── PERSON1_REPORT.md               # Original 18-task Module 1 delivery report
│   └── visual_task_factory_team_playbook.md
├── module1_generator/
│   ├── init_db.py                      # Creates DB if missing & verifies all 7 tables
│   ├── seed_business_data.py           # Seeds Apex Retail Corp data (default seed: 42)
│   ├── generate_tasks.py               # Generates 18 base chart tasks (6 per domain)
│   ├── generate_advanced_tasks.py      # Generates 18 medium/hard chart tasks (6 per domain)
│   ├── generate_clock_tasks.py         # Generates 24 analog-clock tasks (8 per difficulty)
│   ├── migrate_latest.py               # Non-destructive setup/upgrade to all 60 tasks
│   └── README.md
├── module2_router/
│   ├── model_clients.py                # Unified VLMRouter across 6 API providers
│   └── run_evaluations.py              # CLI batch runner with domain/difficulty filters
└── module3_dashboard/
    ├── verifier.py                     # Deterministic JSON parser & answer verifier
    ├── README.md
    └── web/                            # Django 5 + Plotly benchmark & Playground UI
        ├── manage.py
        ├── benchmark/                  # Views, analytics, manual Playground helpers, CSS & SVG
        └── vtf_site/                   # Django settings, URLs & WSGI entry point
```

---

## Quickstart

### Prerequisites

- **Python 3.10+**
- **PostgreSQL 15+** (local installation or hosted PostgreSQL such as Neon or Supabase)
- At least one configured VLM provider API key (for running Module 2 evaluations or live Playground calls)

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/Jigil-ak/Visual-Task-Factory.git
cd Visual-Task-Factory
python -m venv venv
```

Activate the virtual environment and install packages:

**Windows (PowerShell):**
```powershell
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your `DATABASE_URL` plus the API keys for whichever VLM providers you want to benchmark:

```powershell
Copy-Item .env.example .env   # macOS/Linux: cp .env.example .env
```

```env
DATABASE_URL=postgresql://postgres:password@localhost:5432/visual_task_factory
IMAGES_DIR=dataset/images

GEMINI_API_KEY=your_gemini_key_here
OPENROUTER_API_KEY=your_openrouter_key_here
ZAI_API_KEY=your_zai_key_here
NVIDIA_API_KEY=your_nvidia_key_here
CLOUDFLARE_API_TOKEN=your_cloudflare_token_here
CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id_here
# Optional for Groq Vision models:
GROQ_API_KEY=your_groq_key_here
```

### 3. Initialize or Upgrade the Database & Tasks (Module 1)

Run the repeatable migration script from the project root to bring any fresh or existing database up to date:

```bash
python module1_generator/migrate_latest.py
```

`migrate_latest.py` safely:
1. Creates the database if missing and applies `db/schema.sql` (including `manual_cases` and `manual_runs`).
2. Seeds any empty business tables (`sales_orders`, `inventory_stock`, `support_tickets`) using seed `42`.
3. Registers all **36 business-chart tasks** and **24 analog-clock tasks** idempotently without deleting existing data or calling model APIs.

<details>
<summary>Individual Module 1 scripts (for selective seeding, clock-only setup, or resetting)</summary>

```bash
python module1_generator/init_db.py
python module1_generator/seed_business_data.py --seed 42    # Pass --reset to truncate & re-seed
python module1_generator/generate_tasks.py --seed 42        # Pass --clear to wipe tasks & PNGs first
python module1_generator/generate_advanced_tasks.py
python module1_generator/generate_clock_tasks.py            # Standalone; needs schema only
```

</details>

### 4. Evaluate Vision-Language Models (Module 2)

Inspect configured providers and verified free-tier vision models:

```bash
python module2_router/run_evaluations.py --list-models
```

Run evaluations across the recommended lineup or filter by model, domain, difficulty, or task IDs:

```bash
# Run all missing/errored tasks across configured recommended models
python module2_router/run_evaluations.py --recommended --retry-errors

# Run only the analog-clock benchmark suite
python module2_router/run_evaluations.py --recommended --domain clock

# Quick pilot on a single model & slice
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --domain clock --difficulty medium --limit 2

# Evaluate specific task IDs
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --task-ids 19 20 21
```

### 5. Verify Responses & Launch the Dashboard (Module 3)

Run the deterministic verifier via CLI (or click **Run Verifier** inside the web UI):

```bash
python module3_dashboard/verifier.py
```

Start the Django development server:

```bash
python module3_dashboard/web/manage.py runserver
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) in your browser.

---

## Dataset & Task Taxonomy

### Synthetic Business Tables (Apex Retail Corp, Seed `42`)

| Table | Seeded Rows | Coverage & Signals |
| :--- | :---: | :--- |
| `sales_orders` | 600 | 12 months (`2025-05` to `2026-04`), 4 regions (`North`, `South`, `East`, `West`), 5 categories (`Electronics`, `Furniture`, `Apparel`, `Home`, `Sports`) with holiday seasonality |
| `inventory_stock` | 120 | 3 warehouses (`WH-Alpha`, `WH-Beta`, `WH-Gamma`) across 5 categories; ~30% SKUs placed below `reorder_point` |
| `support_tickets` | 400 | 4 departments (`Billing`, `Technical`, `Shipping`, `Returns`), 4 priority levels (`Low`, `Medium`, `High`, `Critical`), resolution hours, and inversely correlated CSAT scores (`1–5`) |

### Visual Tasks Suite (60 Total Tasks)

| Generator Script | Tasks | Domains | Difficulty Breakdown | Chart / Task Types |
| :--- | :---: | :--- | :--- | :--- |
| `generate_tasks.py` | 18 | `sales`, `inventory`, `support` (6 each) | 2 `easy`, 2 `medium`, 2 `hard` per domain | `bar`, `pie`, `line`, `grouped_bar` |
| `generate_advanced_tasks.py` | 18 | `sales`, `inventory`, `support` (6 each) | 3 `medium`, 3 `hard` per domain | `bar`, `line`, `grouped_bar` |
| `generate_clock_tasks.py` | 24 | `clock` | 8 `easy` (with numerals), 8 `medium` (no numerals), 8 `hard` (dual clocks, elapsed minutes) | `clock` |

### Strict Prompt & Verification Contract

Every `question` stored in `visual_tasks` ends with the exact JSON instruction:

```text
Respond ONLY with valid JSON in this exact format without any extra text: {"answer": "<your_answer>"}
```

`module3_dashboard/verifier.py` extracts `{"answer": ...}` (stripping markdown code fences and falling back to regex `{...}` matching) and applies type-specific verification:

| Verifier Type | Validation Rule | Tolerance |
| :--- | :--- | :--- |
| `exact` | Case-insensitive, whitespace-stripped string comparison | Unused (`0.02` / `0.0`) |
| `boolean` | Normalized boolean matching (`true`/`yes`/`1`/`y`/`t` vs `false`/`no`/`0`/`n`/`f`) | Unused (`0.02`) |
| `numeric` | Strips whitespace, `$`, `,`, `%`, `€`, `£`, `₹`; passes when `abs(pred - gt) <= max(abs(gt) * tolerance, 1e-6)` | `0.02` default, `0.05` on hard chart estimation, `0.0` on exact elapsed-minute clock tasks |

#### Error Taxonomy (`error_type`)

- `none` — Valid JSON answer matching ground truth.
- `wrong_answer` — Valid JSON and compatible type, but value does not match ground truth.
- `parse_failure` — Empty response or missing valid JSON containing an `"answer"` key.
- `type_mismatch` — Parsed answer cannot be coerced to `numeric` or `boolean` when required.
- `api_error` — Provider call failed after retries (recorded by Module 2; excluded from Module 3 answer accuracy).

---

## Multi-Provider VLM Router (`module2_router/`)

`VLMRouter` (`module2_router/model_clients.py`) runs deterministic `temperature=0.0` inference with automatic provider routing from model IDs as well as explicit `provider:model_id` prefixes (e.g., `nvidia:google/gemma-3-12b-it` or `openrouter:nvidia/nemotron-3.5-super-vl:free`). It retries transient `408`/`409`/`429`/`5xx`/network errors via `tenacity` (up to 4 total attempts with exponential backoff), fails fast on missing keys or zero-quota errors via `NonRetryableProviderError`, and preserves `reasoning_content` when OpenAI-compatible responses return blank `content`.

| Provider | Required `.env` Variable(s) | SDK / Transport | Verified Free-Tier Vision Models (`RECOMMENDED_FREE_MODELS`) |
| :--- | :--- | :--- | :--- |
| `google` | `GEMINI_API_KEY` | `google-genai` (`PIL.Image`) | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-4-hydrogen`, `gemma-4-26b-a4b-it` |
| `nvidia` | `NVIDIA_API_KEY` | OpenAI-compatible (`integrate.api.nvidia.com/v1`) | `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `minimaxai/minimax-m3.1-flash`, `stepfun-ai/step-5-preview`, `thinkingmachines/inkling-2-small` |
| `cloudflare` | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | OpenAI-compatible Workers AI (`ai/v1`) | `@cf/meta/llama-4-scout-17b-16e-instruct`, `@cf/mistralai/mistral-small-3.1-24b-instruct`, `@cf/qwen/qwen3.8-27b`, `@cf/google/gemma-4-26b-a4b-it` |
| `openrouter` | `OPENROUTER_API_KEY` | OpenAI-compatible (`openrouter.ai/api/v1`) | `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free` |
| `groq` | `GROQ_API_KEY` | `groq` SDK (Base64 data URI) | `meta-llama/llama-4-scout-17b-16e-instruct`, `meta-llama/llama-4-maverick-17b-128e-instruct` |
| `zai` | `ZAI_API_KEY` | OpenAI-compatible (`api.z.ai/api/paas/v4`) | `glm-4.6v-flash` |

### `run_evaluations.py` CLI Options

| Flag | Description |
| :--- | :--- |
| `--models M1 M2 ...` | Space-separated VLM identifiers to benchmark (supports any provider/model ID) |
| `--recommended` | Run the curated 6-model `DEFAULT_RECOMMENDED_MODELS` lineup for configured `.env` keys |
| `--list-models` | Display configured `.env` provider status and verified free models |
| `--domain {sales,inventory,support,clock}` | Evaluate only tasks in the selected domain |
| `--difficulty {easy,medium,hard}` | Evaluate only tasks at the selected difficulty |
| `--limit N` | Evaluate only the first `N` tasks ordered by `task_id` |
| `--task-ids ID ...` | Evaluate specific `task_id` values |
| `--delay SEC` | Delay between live API calls in seconds (default: `1.5`) |
| `--force` | Re-run evaluations even if `(task_id, model_name)` already exists |
| `--retry-errors` | Re-run only records previously saved with `error_type = 'api_error'` |
| `--timeout SEC` | Per-request API timeout in seconds (default: `90.0`) |
| `--max-tokens N` | Max completion tokens for OpenAI-compatible and Groq models (default: `8192`) |

---

## Dashboard, Scoring & Playground (`module3_dashboard/`)

The Django 5 web application operates without a separate Django database (`DATABASES = {}` in `vtf_site/settings.py`, cookie-backed messages, parameterized `psycopg2` queries via `db/db_utils.py`) and enforces upload hardening on the Playground (`PNG`/`JPEG`/`WEBP` only, `< 10 MB`, `<= 30 MP`, EXIF orientation normalization, `X-Content-Type-Options: nosniff`).

| Route | Page | What It Displays |
| :--- | :--- | :--- |
| `/` | **Dashboard** | KPI cards (`Tasks Generated`, `Verified Answers`, `Avg. Model Accuracy`, `Models Evaluated`), **Task Preview** (hardest task in view), Plotly charts (model leaderboard, difficulty drop-off, evaluation outcomes, latency box plot, domain heatmap, tasks by chart type), and the **Evaluation Results** scorecard |
| `/matrix/` | **Evaluations** | Task-by-model matrix with search (`?q=...` by task ID, question, domain, chart type, or difficulty) and 7 distinct states (`✓` Correct, `×` Wrong answer, `P` Parse failure, `T` Type mismatch, `!` API error, `?` Unverified, `—` Not evaluated) |
| `/inspector/` | **Task Inspector** | Task selector with toggle for errors/unverified answers, task image, question, ground truth, `metadata_json`, and per-model parsed/raw responses and verifier diagnostics |
| `/playground/` | **Playground** | Shared manual testing workspace: pick a dataset task image or upload an image (stored as normalized PNG bytes in PostgreSQL), run any model in `DEFAULT_RECOMMENDED_MODELS` live, and record manual reviews (`needs_review`, `correct`, `incorrect`, accepted answer, and notes) separately from benchmark scores |

### Sidebar & Scoring Formulas

- **Sidebar & Top Bar**: Filter across `Domain`, `Difficulty`, and `Chart type`, search tasks from the top bar, or click **Run Verifier** (`POST /verify/`) to score all non-API-error benchmark responses in the database.
- **Answer accuracy**: `correct verifier-scored responses / verifier-scored responses` (`wrong_answer`, `parse_failure`, and `type_mismatch` count as incorrect; `api_error` and unverified rows are excluded).
- **Provider success**: `(total evaluations - api_error count) / total evaluations`.
- **Task coverage**: `distinct tasks attempted by model / filtered task count`.
- **Scorecard rank**: Prioritizes higher **task coverage**, then fewer **API errors**, then higher **verified answer accuracy**, and finally lower **median latency**.

### Deployment Configuration

For production hosting, configure these environment variables alongside `DATABASE_URL`:

```env
DJANGO_SECRET_KEY=replace-with-a-secure-random-secret
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=your-domain.com,localhost,127.0.0.1
```

---

## Database Schema (`db/schema.sql`)

| Table | Purpose |
| :--- | :--- |
| `sales_orders` | Synthetic regional/category order volume, revenue, and profit |
| `inventory_stock` | Warehouse SKU stock levels, reorder points, and unit costs |
| `support_tickets` | Ticket volume, priority, resolution hours, and CSAT scores |
| `visual_tasks` | Image path, prompt question, deterministic `ground_truth`, `verifier_type`, `tolerance`, and `metadata_json` |
| `model_evaluations` | Per-`(task_id, model_name)` raw VLM response, `parsed_answer`, `is_correct`, `error_type`, and `latency_ms` |
| `manual_cases` | Shared Playground cases storing uploaded/copied PNG bytes (`BYTEA`), optional `source_task_id`, question, and optional `expected_answer` |
| `manual_runs` | Live Playground model outputs and human review verdicts (`correct`, `incorrect`, `needs_review`, `error`), isolated from benchmark metrics |

Indexes: `idx_tasks_domain_diff` on `visual_tasks(domain, difficulty)`, `idx_evals_model` on `model_evaluations(model_name)`, `idx_evals_task` on `model_evaluations(task_id)`, `idx_manual_runs_case` on `manual_runs(case_id)`, and `idx_manual_cases_created` on `manual_cases(created_at DESC)`.

---

## Additional Documentation

- [Module 1 Generator Guide](module1_generator/README.md)
- [Module 3 Verifier & Dashboard Guide](module3_dashboard/README.md)
- [Module 1 Delivery Report](docs/PERSON1_REPORT.md)
- [Hackathon Team Playbook](docs/visual_task_factory_team_playbook.md)
- [PostgreSQL Schema](db/schema.sql)

## License

Licensed under the [Apache License 2.0](LICENSE).
