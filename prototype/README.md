# Local end-to-end prototype

This is the first runnable thin slice of the platform described in the wiki.
It is intentionally small: it processes the existing 50-row January 2009
sample and produces the artifacts that let us see the full shape of the
finished solution.

## Run it

From the repository root:

    .venv\Scripts\python.exe prototype\run_demo.py

By default the run:

1. reads sample_50_rows.csv;
2. applies the January 2009 canonical Silver mapping;
3. writes accepted Silver records to data/silver;
4. writes rejected records to data/quarantine;
5. loads a local star-schema warehouse at data/gold/urban_mobility_demo.sqlite;
6. writes the offline dashboard to dashboard/index.html.

To use the real Bronze Parquet partition while keeping the run small:

    .venv\Scripts\python.exe prototype\run_demo.py --source data\bronze\yellow_taxi\year=2009\month=01\source.parquet --limit 50

Use --limit 0 only when you deliberately want to process the full source
partition. The full January 2009 file is about 14 million rows and is not
needed for the visual preview.

## What the preview demonstrates

- source lineage and partition metadata;
- source-aligned Bronze to canonical Silver transformation;
- transparent quality acceptance and quarantine;
- one FactTrip row per accepted completed trip;
- reusable date, time, vendor, and payment dimensions;
- warehouse views for daily, hourly, vendor, and payment analysis;
- a dashboard-ready artifact without requiring Power BI or a running server.

The local SQLite warehouse is a portable stand-in for the SQL Server target.
The equivalent SQL Server table definitions are in
databases/migrations/V001__prototype_warehouse.sql.

## Next implementation step

Once the SQL Server Express instance is reachable, run the migration, point
the loader at SQL Server, and replace the local dashboard with a Power BI
semantic model over analytics views. The prototype intentionally keeps the
warehouse grain and field names stable so that transition is small.

