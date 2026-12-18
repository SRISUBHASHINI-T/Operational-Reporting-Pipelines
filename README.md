# Retail Analytics Notebooks (Microsoft Fabric / PySpark)

Four production-style reporting notebooks for a multi-brand, multi-store retail
group. Each one reads from a Fabric Lakehouse, applies business logic in
PySpark/pandas, and emails a formatted report (Excel or HTML) on a schedule.

> All brands, stores, tables, columns, terminal IDs and e-mail addresses are
> **fictional**. The logic mirrors real reporting pipelines; the data model is
> illustrative.

| # | Notebook | Output | What it shows |
|---|----------|--------|---------------|
| 01 | `store_payment_reconciliation` | Excel (4 sheets) | Per store, per day: POS card/UPI vs card-terminal + UPI-aggregator collections, cash register deposits, implied cash per order |
| 02 | `hr_headcount_change_report` | HTML email | Multi-entity headcount pivots + changes since last run (added / exited employees, department deltas) |
| 03 | `weekly_brand_performance` | Excel dashboard | Brand-wise week & MTD sales vs target, GRN, returns, payments, stock value, margin, stock cover |
| 04 | `daily_sales_snapshot` | HTML email | Store-wise daily sale, MTD vs target, shortfall and run-rate needed for the rest of the week |

## Techniques demonstrated

**Reconciliation**
- Grouping by *(order, date)* on both the sale-event and payment sides so
  multi-day orders (advance + balance, edits, returns) land on the right day.
- Implied cash per order-day = sale amount − non-cash payments, with an
  advance/balance stage label derived from event ordering (window functions).
- Sign correction for coupon reversals that arrive as positive amounts.
- Many-to-one terminal → store mapping; two collection sources combined for UPI.
- Configurable consolidated window: month-to-date, rolling N days, or rerun a past month.

**Data quality**
- Harmonising schemas across entity tables (typos, spaces, punctuation in headers).
- Fixing day/month swapped dates that arrive pre-parsed from spreadsheets.
- Cleaning currency strings, trimming keys, de-duplicating on composite keys.
- A freshness gate that stops the run if upstream loads haven't landed.

**Business logic**
- Carving a sub-brand out of one brand's online sales by a maker-name regex and
  attributing it to another brand.
- Avoiding double counting when a legacy POS already includes online orders.
- Unpivoting wide target sheets with `stack()`; combining brand + sub-brand targets.
- Shortfall spread across the remaining days of the week.
- Snapshot-diff change tracking where the snapshot is only overwritten after a
  successful send.

**Output**
- Styled `openpyxl` workbooks (conditional fills on differences, frozen panes, filters).
- Email-safe inline-styled HTML tables with totals rows/columns.

## Repo layout

```
01_store_payment_reconciliation.py
02_hr_headcount_change_report.py
03_weekly_brand_performance.py
04_daily_sales_snapshot.py
generate_sample_data.py        # fictional tables for notebook 01  -> csv/
generate_sample_data_02.py     # fictional tables for notebook 02  -> csv_02/
generate_sample_data_03.py     # fictional tables for notebook 03  -> csv_03/
generate_sample_data_04.py     # fictional tables for notebook 04  -> csv_04/
run_local.py                   # run any notebook on your laptop (no Fabric needed)
requirements.txt
.env.example
```

The `.py` files use `# ── CELL n` markers; paste each block into a Fabric (or
Databricks / Synapse) notebook cell, or import the file directly.

## Try it locally (no Fabric workspace needed)

Each notebook has its own sample-data script. The data is fictional but built
to exercise the logic: messy headers, swapped dates, multi-day orders, a
sub-brand to carve out, a late data load, and so on (see each script's docstring).

```bash
pip install -r requirements.txt        # PySpark needs Java 17+
python generate_sample_data_03.py      # or generate_sample_data.py / _02 / _04
python run_local.py 03                 # or 01 / 02 / 04
```

`run_local.py` loads the CSVs as local Spark views, maps the Fabric table names
(`lake_refined.web_banyan.sale_ledger`, ...) onto them, and runs the notebook
unchanged with `SEND_EMAIL=false`. Reports land in `output/`:

| Notebook | Output |
|----------|--------|
| 01 | `output/01_store_recon.xlsx` |
| 02 | `output/02_hr_headcount.html` |
| 03 | `output/03_weekly_brand_dashboard.xlsx` |
| 04 | `output/04_daily_snapshot.html` |

Notes:
- Notebook 04's freshness gate expects yesterday's sales and **today's** loads,
  so generate its data on the day you run it. `python generate_sample_data_04.py --late-load`
  leaves out one schema's loads so you can watch the gate stop the run.
- Notebook 03 reports the last completed Mon-Sun week; set `REPORT_WEEK_END=2026-10-11`
  (env var or in the config cell) to rerun a past week.

## Running in Fabric

1. Copy `.env.example` to `.env` (or set the same keys as notebook environment
   variables / Key Vault secrets). **Never commit real credentials.**
2. Point the table constants at the top of each notebook to your lakehouse.
3. To use the sample data instead: upload a notebook's CSVs to the Lakehouse and
   load each into the table its file name gives (e.g. `lake_serve.mart.purch_inv_banyan.csv`
   -> table `lake_serve.mart.purch_inv_banyan`). Several notebooks share table
   names (e.g. `web_banyan.sale_ledger`) with different sample contents, so load
   one notebook's data set at a time.
4. Set `SEND_EMAIL=false` for a dry run that builds the report without sending
   it (notebook 02 then also leaves its snapshot table untouched).

## Requirements

Python 3.10+, PySpark 3.4+, pandas, openpyxl, pytz (see `requirements.txt`).
