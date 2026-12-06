# Module 1: Visual task generation

The generator builds chart images, questions, and deterministic ground-truth answers from the seeded business tables.

## Generate tasks

From the project root, set up the database and original 18-task set if needed, then generate the additional medium and hard tasks:

```powershell
python module1_generator/init_db.py
python module1_generator/seed_business_data.py
python module1_generator/generate_tasks.py
python module1_generator/generate_advanced_tasks.py
```

The additional generator creates 18 business-chart tasks: three medium and three hard questions for each of sales, inventory, and support. It writes chart PNGs to `dataset/images` and skips task image paths already registered in `visual_tasks`.

The independent clock generator creates 24 analog-clock image tasks (8 per difficulty) without querying the business tables:

```powershell
python module1_generator/generate_clock_tasks.py
```

It requires the PostgreSQL schema because task rows are stored in `visual_tasks`. Clock images are generated in `dataset/images` and answer metadata is derived from the same deterministic clock times used to draw the hands.

To create just the clock suite on a new database without loading sales, inventory, or support data:

```powershell
python module1_generator/init_db.py
python module1_generator/generate_clock_tasks.py
```

## Update an existing checkout

After pulling the latest code, colleagues can bring a database up to the current schema and 60-task dataset (36 business charts plus 24 clock tasks) with one repeatable command:

```powershell
python module1_generator/migrate_latest.py
```

The migration applies the idempotent schema (including Playground storage), fills only empty business-data tables, and creates missing task rows/images. It does not truncate existing data, alter evaluation rows, or call model APIs. Set `DATABASE_URL` in the project `.env` first. The migration uses seed `42` to match the shared dataset.

To fill missing evaluations across the configured recommended models, run the separate provider calls and verifier after migration:

```powershell
python module2_router/run_evaluations.py --recommended --retry-errors
python module3_dashboard/verifier.py
```

Evaluation calls use configured provider credentials and may be limited by provider quotas.

For a small pilot with one model, evaluate two clock tasks at each difficulty, then verify the responses:

```powershell
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --domain clock --difficulty easy --limit 2
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --domain clock --difficulty medium --limit 2
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --domain clock --difficulty hard --limit 2
python module3_dashboard/verifier.py
```

Run the full clock suite against configured recommended models with `python module2_router/run_evaluations.py --recommended --domain clock`.

## Evaluate with Module 2

Use the task IDs printed by the generator/database and run selected models against them:

```powershell
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --task-ids 19 20 21
```

Then calculate verified scores:

```powershell
python module3_dashboard/verifier.py
```
