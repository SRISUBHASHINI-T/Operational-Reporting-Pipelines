"""
Run any of the notebooks on your laptop against the generated sample data,
with no Fabric workspace and no e-mail sent.

    pip install -r requirements.txt          # needs Java 17+ for PySpark
    python generate_sample_data_03.py
    python run_local.py 03

How it works: every CSV in the notebook's sample folder is loaded as a local
Spark view, and the `spark` object handed to the notebook transparently maps
Fabric three-part names (lake_refined.web_banyan.sale_ledger) to those views.
The notebook source itself runs unchanged, with SEND_EMAIL=false.
Reports are written to ./output/.
"""

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTEBOOKS = {
    "01": ("01_store_payment_reconciliation.py", "csv"),
    "02": ("02_hr_headcount_change_report.py", "csv_02"),
    "03": ("03_weekly_brand_performance.py", "csv_03"),
    "04": ("04_daily_sales_snapshot.py", "csv_04"),
}
# generate_sample_data.py (notebook 01) writes short file names -> full table names
NB01_TABLES = {
    "sale_headers": "lake_refined.web_banyan.sale_headers",
    "sale_ledger": "lake_refined.web_banyan.sale_ledger",
    "tender_log": "lake_refined.web_banyan.tender_log",
    "edc_settlements": "lake_serve.mart.edc_settlements",
    "qr_collections": "lake_serve.mart.qr_collections",
}
TABLE_NAME = re.compile(r"\b(lake_refined|lake_serve)\.(\w+)\.(\w+)\b")


def view_name(table):
    return table.replace(".", "__")


def rewrite(text):
    return TABLE_NAME.sub(lambda m: view_name(m.group(0)), text)


class _Reader:
    def __init__(self, reader):
        self._r = reader

    def table(self, name):
        return self._r.table(rewrite(name))

    def __getattr__(self, item):
        return getattr(self._r, item)


class _Catalog:
    def __init__(self, spark):
        self._s = spark

    def tableExists(self, name):
        return self._s.catalog.tableExists(rewrite(name))

    def __getattr__(self, item):
        return getattr(self._s.catalog, item)


class LocalSpark:
    """Stands in for Fabric's `spark`: same API, table names mapped to local views."""

    def __init__(self, spark):
        self._s = spark

    def sql(self, query, *a, **k):
        return self._s.sql(rewrite(query), *a, **k)

    @property
    def read(self):
        return _Reader(self._s.read)

    @property
    def catalog(self):
        return _Catalog(self._s)

    def __getattr__(self, item):
        return getattr(self._s, item)


class _Session:
    @staticmethod
    def stop():
        raise SystemExit("mssparkutils.session.stop() called - notebook stopped itself (freshness gate).")


class mssparkutils:          # minimal stand-in for the Fabric utility
    session = _Session()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notebook", choices=NOTEBOOKS)
    ap.add_argument("--data", type=Path, help="sample-data folder (default: the notebook's own)")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    a = ap.parse_args()

    script, default_data = NOTEBOOKS[a.notebook]
    data = a.data or ROOT / default_data
    if not data.exists():
        sys.exit(f"No sample data in {data} - run the matching generate_sample_data script first.")
    a.out.mkdir(parents=True, exist_ok=True)

    os.environ["SEND_EMAIL"] = "false"
    os.environ["WEEKLY_OUT_PATH"] = str(a.out / "03_weekly_brand_dashboard.xlsx")

    from pyspark.sql import SparkSession
    spark = (SparkSession.builder.master("local[2]").appName(f"notebook-{a.notebook}")
             .config("spark.ui.enabled", "false")
             .config("spark.ui.showConsoleProgress", "false")
             .config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.session.timeZone", "UTC").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")

    for csv in sorted(data.glob("*.csv")):
        table = NB01_TABLES.get(csv.stem) or (
            f"lake_serve.mart.{csv.stem}" if csv.stem.startswith("till_cash_") else csv.stem)
        (spark.read.option("header", True).option("inferSchema", True).option("multiLine", True)
         .csv(str(csv)).createOrReplaceTempView(view_name(table)))

    ns = {"spark": LocalSpark(spark), "mssparkutils": mssparkutils, "__name__": "__notebook__"}
    code = compile((ROOT / script).read_text(encoding="utf-8"), script, "exec")
    exec(code, ns)

    # Save whatever report the notebook built
    if "excel_bytes" in ns:
        path = a.out / "01_store_recon.xlsx"
        path.write_bytes(ns["excel_bytes"])
        print(f"\nReport written: {path}")
    for var, fname in [("email_body", "02_hr_headcount.html"), ("html_body", "04_daily_snapshot.html")]:
        if var in ns:
            path = a.out / fname
            path.write_text(ns[var], encoding="utf-8")
            print(f"\nReport written: {path}")
    if a.notebook == "03":
        print(f"\nReport written: {os.environ['WEEKLY_OUT_PATH']}")


if __name__ == "__main__":
    main()
