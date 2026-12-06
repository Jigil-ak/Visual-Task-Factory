# Visual Task Factory

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Django 5+](https://img.shields.io/badge/Django-5%2B-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

**Visual Task Factory** is an end-to-end automated multimodal AI benchmarking platform that evaluates how accurately Vision-Language Models (VLMs) interpret business charts, visual encodings, and quantitative relationships.

Instead of relying on static public benchmarks vulnerable to memorization, the system generates synthetic enterprise records (**Apex Retail Corp**) in PostgreSQL, programmatically computes deterministic ground-truth answers from live SQL queries prior to rendering high-resolution charts, routes image + reasoning tasks across six VLM API providers with strict JSON enforcement, verifies every response deterministically, and presents diagnostics in an interactive Django + Plotly dashboard.

---

## Key Capabilities

- **Programmatic Task & Ground-Truth Generation (`module1_generator/`)**: Deterministically seeds 1,120 synthetic enterprise rows across sales, inventory, and support tables, then renders **36 chart reasoning tasks** (18 base + 18 advanced) at 150 DPI with ground-truth values derived directly from Pandas DataFrames before plotting.
- **Visual Stress Testing**: Progresses from labeled `easy` charts with gridlines to `medium` multi-series line/grouped-bar charts and `hard` gridless monochrome or multi-step analytical tasks designed to isolate visual estimation vs. arithmetic failures.
- **Unified Multi-Provider VLM Router (`module2_router/`)**: Dispatches multimodal prompts across **Google Gemini**, **NVIDIA NIM**, **Cloudflare Workers AI**, **OpenRouter**, **Groq**, and **Z.AI** with exponential-backoff retries (`tenacity`), latency tracking, and idempotent PostgreSQL persistence.
- **Deterministic Verifier (`module3_dashboard/verifier.py`)**: Extracts strict `{"answer": "<your_answer>"}` JSON payloads, validates `exact`, `boolean`, and tolerance-aware `numeric` answers, and classifies failures into `none`, `wrong_answer`, `parse_failure`, `type_mismatch`, or `api_error`.
- **Interactive Benchmark Dashboard (`module3_dashboard/web/`)**: Django 5 + Plotly web app directly reading the shared PostgreSQL database (no separate Django ORM database or migrations required) with Overview KPIs, a task-by-model Comparison Matrix, a Failure Inspector, sidebar filtering, and one-click verification.

---

## Architecture

```mermaid
flowchart LR
    subgraph M1["Module 1: Synthetic Data & Chart Factory"]
        Init["init_db.py"] --> Seed["seed_business_data.py"]
        Seed --> Gen1["generate_tasks.py (18 base tasks)"]
        Seed --> Gen2["generate_advanced_tasks.py (18 advanced tasks)"]
    end

    PG[("PostgreSQL: visual_task_factory")]
    IMG["dataset/images/*.png (36 charts @ 150 DPI)"]

    Gen1 --> PG
    Gen2 --> PG
    Gen1 --> IMG
    Gen2 --> IMG

    subgraph M2["Module 2: Multi-Provider VLM Router"]
        Runner["run_evaluations.py"] --> Router["VLMRouter (model_clients.py)"]
        Router --> Providers["Google | NVIDIA | Cloudflare | OpenRouter | Groq | Z.AI"]
    end

    PG --> Runner
    IMG --> Router
    Providers --> PG

    subgraph M3["Module 3: Verifier & Django Dashboard"]
        Verifier["verifier.py"] --> Web["Django + Plotly Dashboard"]
        Web --> Views["Overview / | Matrix /matrix/ | Inspector /inspector/"]
    end

    PG <--> Verifier
    PG --> Web
    IMG --> Web
```

---

## Sample Generated Charts

Each difficulty tier targets a distinct visual reasoning challenge:

| Easy (`exact`, gridlines + value labels) | Medium (`boolean` / `exact`, grouped comparisons) | Hard (`numeric`, gridless monochrome estimation) |
| :---: | :---: | :---: |
| ![Easy Sales Bar Chart](dataset/images/sales_bar_easy_001.png) | ![Medium Sales Grouped Bar Chart](dataset/images/sales_grouped_bar_medium_002.png) | ![Hard Sales Bar Chart](dataset/images/sales_bar_hard_001.png) |
| *Which region generated the highest total revenue?* | *Did Electronics generate higher total profit than Furniture in every region? Answer true or false.* | *What is the approximate difference in total revenue between the highest and second-highest category? Provide a numeric value without currency symbols.* |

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
│   └── images/                         # 36 generated 150 DPI PNG charts
├── db/
│   ├── schema.sql                      # 5-table PostgreSQL schema & indexes
│   └── db_utils.py                     # Shared psycopg2 connection & query helpers
├── docs/
│   ├── PERSON1_REPORT.md               # Module 1 delivery & task inventory report
│   └── visual_task_factory_team_playbook.md
├── module1_generator/
│   ├── init_db.py                      # Creates DB if missing & applies schema.sql
│   ├── seed_business_data.py           # Seeds Apex Retail Corp data (default seed: 42)
│   ├── generate_tasks.py               # Generates 18 base tasks (6 per domain)
│   ├── generate_advanced_tasks.py      # Generates 18 medium/hard tasks (6 per domain)
│   └── README.md
├── module2_router/
│   ├── model_clients.py                # Unified VLMRouter across 6 providers
│   └── run_evaluations.py              # CLI batch evaluation runner
└── module3_dashboard/
    ├── verifier.py                     # Deterministic JSON parser & answer verifier
    ├── README.md
    └── web/                            # Django 5 + Plotly benchmark UI
        ├── manage.py
        ├── benchmark/                  # Views, analytics, templates & CSS
        └── vtf_site/                   # Django settings, URLs & WSGI entry point
```

---

## Quickstart

### Prerequisites

- **Python 3.10+**
- **PostgreSQL 15+** (local installation or hosted PostgreSQL such as Neon or Supabase)
- At least one configured VLM provider API key (for running Module 2 evaluations)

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

### 3. Initialize Database, Seed Data & Generate Visual Tasks (Module 1)

Run the repeatable latest migration from the project root to bring any database up to date (applies the current PostgreSQL schema and registers 36 business-chart tasks plus 24 clock-image tasks without deleting existing data or evaluation rows):

```powershell
python module1_generator/migrate_latest.py
```

Or run each Module 1 script individually:

Run all Module 1 scripts from the project root:

```bash
python module1_generator/init_db.py
python module1_generator/seed_business_data.py --seed 42
python module1_generator/generate_tasks.py --seed 42
python module1_generator/generate_advanced_tasks.py
```

- `init_db.py` automatically creates the target database if it does not exist, executes `db/schema.sql`, and verifies all 5 tables.
- `seed_business_data.py` is idempotent by default; pass `--reset` to truncate and re-seed business tables.
- `generate_tasks.py` is idempotent by default; pass `--clear` to truncate `visual_tasks` (cascading `model_evaluations`) and delete existing PNGs before regenerating.
- `generate_advanced_tasks.py` appends the 18 additional medium/hard tasks while skipping any `image_path` already present in `visual_tasks`.

### 4. Evaluate Vision-Language Models (Module 2)

Inspect configured providers and verified free-tier models:

```bash
python module2_router/run_evaluations.py --list-models
```

Run evaluations across all configured recommended models, or target specific models/tasks:

```bash
# Run the curated multi-provider suite using configured .env keys
python module2_router/run_evaluations.py --recommended

# Benchmark specific models on a subset of tasks
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite nvidia/nemotron-3.5-super-vl-120b-a12b --limit 10

# Evaluate specific task IDs
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --task-ids 19 20 21
```

### 5. Verify Responses & Launch the Dashboard (Module 3)

Run the deterministic verifier via CLI (or trigger it directly inside the dashboard UI):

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

### Visual Tasks Suite (36 Total Tasks)

| Generator Script | Tasks | Domains | Difficulty Breakdown | Chart Types |
| :--- | :---: | :--- | :--- | :--- |
| `generate_tasks.py` | 18 | `sales`, `inventory`, `support` (6 each) | 2 `easy`, 2 `medium`, 2 `hard` per domain | `bar`, `pie`, `line`, `grouped_bar` |
| `generate_advanced_tasks.py` | 18 | `sales`, `inventory`, `support` (6 each) | 3 `medium`, 3 `hard` per domain | `bar`, `line`, `grouped_bar` |

### Strict Prompt & Verification Contract

Every `question` stored in `visual_tasks` ends with the exact JSON instruction:

```text
Respond ONLY with valid JSON in this exact format without any extra text: {"answer": "<your_answer>"}
```

`module3_dashboard/verifier.py` extracts `{"answer": ...}` (stripping markdown code fences and falling back to regex `{...}` matching) and applies type-specific verification:

| Verifier Type | Validation Rule | Default Tolerance |
| :--- | :--- | :---: |
| `exact` | Case-insensitive, whitespace-stripped string comparison | `0.02` (unused) |
| `boolean` | Normalized boolean matching (`true`/`yes`/`1`/`y`/`t` vs `false`/`no`/`0`/`n`/`f`) | `0.02` (unused) |
| `numeric` | Strips whitespace, `$`, `,`, `%`, `€`, `£`, `₹`; passes when `abs(pred - gt) <= max(abs(gt) * tolerance, 1e-6)` | `0.02` (`0.05` on hard visual estimation tasks) |

#### Error Taxonomy (`error_type`)

- `none` — Valid JSON answer matching ground truth.
- `wrong_answer` — Valid JSON and compatible type, but value does not match ground truth.
- `parse_failure` — Empty response or missing valid JSON containing an `"answer"` key.
- `type_mismatch` — Parsed answer cannot be coerced to `numeric` or `boolean` when required.
- `api_error` — Provider call failed after retries (recorded by Module 2; excluded from Module 3 answer accuracy).

---

## Multi-Provider VLM Router (`module2_router/`)

`VLMRouter` (`module2_router/model_clients.py`) supports automatic provider routing from model IDs as well as explicit `provider:model_id` prefixes (for example, `nvidia:google/gemma-3-12b-it` or `openrouter:nvidia/nemotron-3.5-super-vl:free`).

| Provider | Required `.env` Variable(s) | SDK / Transport | Verified Free-Tier Vision Models |
| :--- | :--- | :--- | :--- |
| `google` | `GEMINI_API_KEY` | `google-genai` (`PIL.Image`) | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-4-hydrogen`, `gemma-4-26b-a4b-it` |
| `nvidia` | `NVIDIA_API_KEY` | OpenAI-compatible (`integrate.api.nvidia.com/v1`) | `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `minimaxai/minimax-m3.1-flash`, `stepfun-ai/step-5-preview`, `thinkingmachines/inkling-2-small` |
| `cloudflare` | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | OpenAI-compatible Workers AI (`ai/v1`) | `@cf/meta/llama-4-scout-17b-16e-instruct`, `@cf/mistralai/mistral-small-3.1-24b-instruct`, `@cf/qwen/qwen3.8-27b`, `@cf/google/gemma-4-26b-a4b-it` |
| `openrouter` | `OPENROUTER_API_KEY` | OpenAI-compatible (`openrouter.ai/api/v1`) | `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free` |
| `groq` | `GROQ_API_KEY` | `groq` SDK (Base64 data URI) | `meta-llama/llama-4-scout-17b-16e-instruct`, `meta-llama/llama-4-maverick-17b-128e-instruct` |
| `zai` | `ZAI_API_KEY` | OpenAI-compatible (`api.z.ai/api/paas/v4`) | `glm-4.6v-flash` |

### `run_evaluations.py` CLI Options

| Flag | Description |
| :--- | :--- |
| `--models M1 M2 ...` | Space-separated VLM identifiers to benchmark |
| `--recommended` | Run the curated multi-provider lineup for configured `.env` keys |
| `--list-models` | Display configured `.env` provider status and verified free models |
| `--limit N` | Evaluate only the first `N` tasks ordered by `task_id` |
| `--task-ids ID ...` | Evaluate specific `task_id` values |
| `--delay SEC` | Delay between live API calls in seconds (default: `1.5`) |
| `--force` | Re-run evaluations even if `(task_id, model_name)` already exists |
| `--retry-errors` | Re-run only records previously saved with `error_type = 'api_error'` |
| `--timeout SEC` | Per-request API timeout in seconds (default: `90.0`) |
| `--max-tokens N` | Max completion tokens for OpenAI-compatible and Groq models (default: `8192`) |

---

## Dashboard & Scoring Definitions (`module3_dashboard/`)

The Django web application queries PostgreSQL directly through `db/db_utils.py` and uses cookie-based messages with `DATABASES = {}` in `vtf_site/settings.py`.

| Route | Page | What It Displays |
| :--- | :--- | :--- |
| `/` | **Overview** | KPI cards, Plotly charts (model accuracy leaderboard, difficulty breakdown, evaluation outcomes, latency box plot, domain accuracy heatmap), and per-model scorecard |
| `/matrix/` | **Comparison Matrix** | Every filtered task vs. every evaluated model with distinct states (`✓ Correct`, `× Incorrect`, `! API error`, `? Unverified`, `— Not evaluated`) and row/column totals |
| `/inspector/` | **Failure Inspector** | Task selector (with toggle for tasks containing errors or unverified answers), chart PNG, question, ground truth, `metadata_json`, and side-by-side model answers |

### Sidebar & Scoring Formulas

- **Sidebar Controls**: Filter across `Domain`, `Difficulty`, and `Chart type`, or click **⚡ Run Verifier Now** (`POST /verify/`) to score all non-API-error evaluations in the database.
- **Answer accuracy**: `correct verifier-scored responses / verifier-scored responses` (`wrong_answer`, `parse_failure`, and `type_mismatch` count as incorrect; `api_error` and unverified rows are excluded).
- **Provider success**: `(total evaluations - api_error count) / total evaluations`.
- **Task coverage**: `distinct tasks attempted by model / filtered task count`.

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
| `visual_tasks` | Chart PNG path, prompt question, deterministic `ground_truth`, `verifier_type`, `tolerance`, and `metadata_json` |
| `model_evaluations` | Per-`(task_id, model_name)` raw VLM response, `parsed_answer`, `is_correct`, `error_type`, and `latency_ms` |

Indexes: `idx_tasks_domain_diff` on `visual_tasks(domain, difficulty)`, `idx_evals_model` on `model_evaluations(model_name)`, and `idx_evals_task` on `model_evaluations(task_id)`.

---

## Additional Documentation

- [Module 1 Generator Guide](module1_generator/README.md)
- [Module 3 Verifier & Dashboard Guide](module3_dashboard/README.md)
- [Module 1 Delivery Report](docs/PERSON1_REPORT.md)
- [Hackathon Team Playbook](docs/visual_task_factory_team_playbook.md)
- [PostgreSQL Schema](db/schema.sql)

## License

Licensed under the [Apache License 2.0](LICENSE).
