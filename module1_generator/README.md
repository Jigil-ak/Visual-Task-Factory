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

The additional generator creates 18 chart tasks: three medium and three hard questions for each of sales, inventory, and support. It writes chart PNGs to `dataset/images` and skips task image paths already registered in `visual_tasks`.

## Evaluate with Module 2

Use the task IDs printed by the generator/database and run selected models against them:

```powershell
python module2_router/run_evaluations.py --models gemini-3.1-flash-lite --task-ids 19 20 21
```

Then calculate verified scores:

```powershell
python module3_dashboard/verifier.py
```
