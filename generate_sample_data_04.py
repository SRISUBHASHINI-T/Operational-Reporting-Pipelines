"""
Generate fictional source tables for notebook 04 (daily sales snapshot vs target)
as CSV files. Each file is named after the Lakehouse table it should become,
e.g. csv_04/lake_refined.unified.all_bills.csv -> lake_refined.unified.all_bills

    lake_refined.till_erp.bill_headers     Banyan Bayfront store ERP (freshness gate)
    lake_refined.unified.all_bills         ERP + e-commerce bills, all banners, one table
    lake_refined.web_maple.sale_ledger     Maple e-commerce sale events (UTC timestamps)
    lake_refined.web_maple.sale_headers    Maple bills -> outlet label
    lake_refined.mart.day_goal_banyan      wide daily targets, one column per store
    lake_refined.mart.day_goal_maple       wide daily targets (Maple)
    lake_refined.mart.day_goal_lumen       wide daily targets (Lumen sub-brand, summed into Maple)
    lake_refined.mart.popup_goals          long daily targets per pop-up (metro, day_goal)
    lake_refined.mart.ingest_audit         load log for the freshness gate
    lake_refined.voc.place_ratings         Google review rows

Messy bits included on purpose: outlet spellings ("Harbour", "Hill View",
"Bay Front"), a pop-up outlet, online orders that belong to no store, ERP rows
from a 'sysadmin' user and a '(retired)' till, a pop-up target for a different
city that must be ignored, and a failed load row in the audit log.

The freshness gate needs yesterday's ERP bills and TODAY's loads in the audit
log, so generate the data on the day you run the notebook.
Use --late-load to leave out today's web_maple loads and watch the gate stop the run.

Usage:  python generate_sample_data_04.py [--days 45] [--seed 7] [--late-load] [--out csv_04]
"""

import argparse
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))

BANYAN_OUTLETS = {           # canonical store -> label variants seen in source systems
    "Downtown":  ["Banyan Downtown", "Banyan Downtown, Metro City"],
    "Harbor":    ["Banyan Harbor", "Banyan Harbour"],
    "Hillview":  ["Banyan Hillview", "Banyan Hill View"],
    "Lakeside":  ["Banyan Lakeside"],
    "Riverside": ["Banyan Riverside"],
}
BANYAN_POPUP = "Banyan Pop-up, Metro City"
BANYAN_ONLINE = "Banyan Online Store"
MAPLE_OUTLETS = {
    "Downtown":  ["Maple Downtown"],
    "Harbor":    ["Maple Harbour"],
    "Riverside": ["Maple Riverside"],
    "Bayfront":  ["Maple Bay Front", "Maple Bayfront"],
}
MAPLE_ONLINE = "Maple Online"


def local_dt(d):
    return datetime(d.year, d.month, d.day, random.randint(10, 21), random.randint(0, 59), random.randint(0, 59))


def main(days: int, seed: int, out: Path, late_load: bool):
    random.seed(seed)
    out.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    today = now_utc.astimezone(IST).date()
    yesterday = today - timedelta(days=1)
    span = [yesterday - timedelta(days=i) for i in range(days - 1, -1, -1)]
    next_month = (yesterday.replace(day=28) + timedelta(days=4)).replace(day=1)
    target_span = [yesterday.replace(day=1) - timedelta(days=31) + timedelta(days=i)
                   for i in range((next_month - (yesterday.replace(day=1) - timedelta(days=31))).days)]
    tables = {}

    # ---- Banyan Bayfront ERP + unified bills ------------------------------
    erp, unified = [], []
    for d in span:
        for _ in range(random.randint(20, 35)):
            t = local_dt(d)
            amt = round(random.uniform(1500, 16000), 2)
            user = random.choices(["cashier01", "cashier02", "sysadmin"], [48, 48, 4])[0]
            till = random.choices(["Bayfront Till 1", "Bayfront Till 2", "Bayfront Till 3 (retired)"], [48, 48, 4])[0]
            erp.append({"bill_no": f"ERP{len(erp) + 1:07d}", "billed_at": t.strftime("%Y-%m-%d %H:%M:%S"),
                        "collected_inr": amt, "till_user": user, "till_label": till})
            if user != "sysadmin" and "(retired)" not in till:
                unified.append({"banner": "Banyan", "outlet_label": "Banyan Bayfront",
                                "logged_at": t.strftime("%Y-%m-%d %H:%M:%S"), "gross_inr": amt, "source_sys": "ERP"})

        # e-commerce POS bills for the other Banyan stores, plus pop-up and online
        for outlet, labels in BANYAN_OUTLETS.items():
            for _ in range(random.randint(4, 12)):
                unified.append({"banner": "Banyan", "outlet_label": random.choice(labels),
                                "logged_at": local_dt(d).strftime("%Y-%m-%d %H:%M:%S"),
                                "gross_inr": round(random.choice([1499, 2999, 4999, 8999, 15999]) * random.uniform(0.9, 1.1), 2),
                                "source_sys": "ECOM"})
        for label, n in [(BANYAN_POPUP, (2, 6)), (BANYAN_ONLINE, (5, 12))]:
            for _ in range(random.randint(*n)):
                unified.append({"banner": "Banyan", "outlet_label": label,
                                "logged_at": local_dt(d).strftime("%Y-%m-%d %H:%M:%S"),
                                "gross_inr": round(random.uniform(1200, 9000), 2), "source_sys": "ECOM"})
    tables["lake_refined.till_erp.bill_headers"] = erp

    # ---- Maple e-commerce --------------------------------------------------
    ledger, headers = [], []
    for d in span:
        for outlet, labels in list(MAPLE_OUTLETS.items()) + [("Online", [MAPLE_ONLINE])]:
            for _ in range(random.randint(3, 9)):
                ref = f"MP{len(headers) + 1:06d}"
                amt = round(random.uniform(900, 7000), 2)
                when = local_dt(d).replace(tzinfo=IST)
                label = random.choice(labels)
                headers.append({"bill_ref": ref, "receipt_no": f"#MP{len(headers) + 1}", "outlet_label": label})
                ledger.append({"bill_ref": ref, "posted_at": when.astimezone(timezone.utc).isoformat(), "amt_inr": amt})
                # The unified table also carries Maple rows - notebook 04 must filter them out of Banyan
                unified.append({"banner": "Maple", "outlet_label": label,
                                "logged_at": when.strftime("%Y-%m-%d %H:%M:%S"), "gross_inr": amt, "source_sys": "ECOM"})
    tables["lake_refined.unified.all_bills"] = unified
    tables["lake_refined.web_maple.sale_ledger"] = ledger
    tables["lake_refined.web_maple.sale_headers"] = headers

    # ---- Targets ---------------------------------------------------------
    def wide(cols):
        return [{"goal_day": d.isoformat(),
                 **{c: round(v * random.uniform(0.9, 1.15) * (1.25 if d.weekday() >= 5 else 1), 2) for c, v in cols.items()}}
                for d in target_span]

    tables["lake_refined.mart.day_goal_banyan"] = wide(
        {"Downtown": 62000, "Harbor": 60000, "Hillview": 58000, "Lakeside": 61000, "Riverside": 59000, "Bayfront": 230000})
    tables["lake_refined.mart.day_goal_maple"] = wide({"Downtown": 18000, "Harbor": 16000, "Riverside": 17000, "Bayfront": 15000})
    tables["lake_refined.mart.day_goal_lumen"] = wide({"Downtown": 4000, "Harbor": 3000, "Riverside": 3500, "Bayfront": 2500})
    tables["lake_refined.mart.popup_goals"] = [
        {"goal_day": d.isoformat(), "metro": metro, "day_goal": round(v * random.uniform(0.9, 1.1), 2)}
        for d in target_span for metro, v in [("Metro City", 22000), ("North", 15000)]]

    # ---- Load audit (freshness gate) -------------------------------------
    audit = []
    for back in range(7, -1, -1):
        day = today - timedelta(days=back)
        # 'today' loads landed a little while ago, but never before 00:05 IST today
        landed = (max(now_utc - timedelta(hours=2), datetime(day.year, day.month, day.day, 0, 5, tzinfo=IST))
                  if back == 0 else datetime(day.year, day.month, day.day, 6, 30, tzinfo=IST))
        for zone in ["web_banyan", "web_maple"]:
            if back == 0 and late_load and zone == "web_maple":
                continue
            for obj in ["sale_ledger", "sale_headers"]:
                audit.append({"obj_label": obj, "zone_name": zone, "state_flag": "ok",
                              "landed_at": landed.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")})
    audit.append({"obj_label": "sale_ledger", "zone_name": "web_cedar", "state_flag": "failed",
                  "landed_at": now_utc.strftime("%Y-%m-%d %H:%M:%S")})
    tables["lake_refined.mart.ingest_audit"] = audit

    # ---- Google reviews --------------------------------------------------
    review_labels = [l for ls in BANYAN_OUTLETS.values() for l in ls] + ["Banyan Bayfront"] \
        + [l for ls in MAPLE_OUTLETS.values() for l in ls]
    tables["lake_refined.voc.place_ratings"] = [
        {"rated_at": local_dt(d).strftime("%Y-%m-%dT%H:%M:%S"), "outlet_label": random.choice(review_labels),
         "stars": random.choices([5, 4, 3, 2, 1], [55, 25, 10, 5, 5])[0]}
        for d in span[-10:] for _ in range(random.randint(8, 20))]

    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
        print(f"{name:<42} {len(rows):>6} rows")
    print(f"\nReport day (yesterday, IST): {yesterday}" + ("  | web_maple loads withheld (--late-load)" if late_load else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--late-load", action="store_true")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "csv_04")
    a = ap.parse_args()
    main(a.days, a.seed, a.out, a.late_load)
