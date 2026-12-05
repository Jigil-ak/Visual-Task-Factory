# Visual Task Factory

## Bring a database up to date

Set `DATABASE_URL` in `.env`, install the requirements, then run the repeatable latest migration from the project root:

```powershell
pip install -r requirements.txt
python module1_generator/migrate_latest.py
```

This applies the current PostgreSQL schema and registers 36 business-chart tasks plus 24 clock-image tasks without deleting existing data or evaluation rows. See [Module 1](module1_generator/README.md) for setup details and [Module 3](module3_dashboard/README.md) to launch the dashboard.
