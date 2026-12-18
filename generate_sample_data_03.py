"""
Generate fictional source tables for notebook 03 (weekly brand performance)
as CSV files. Each file is named after the Lakehouse table it should become,
e.g. csv_03/lake_serve.mart.purch_inv_banyan.csv -> lake_serve.mart.purch_inv_banyan

Tables (brands: Banyan, Cedar + sister store Fern, Maple + sub-brand Lumen, Willow):

  Purchases (GRN)   lake_serve.mart.purch_inv_{banyan,cedar,maple,lumen}
                    lake_refined.mart.willow_stock_movements   (GRN + returns in one ledger)
  Returns           lake_serve.mart.debit_notes_{banyan,cedar,maple,lumen}
  Payments          lake_serve.mart.outflow_{banyan,cedar,maple,willow}
  Sales             lake_refined.till_erp.bill_headers         (Banyan store ERP)
                    lake_refined.web_{banyan,maple,cedar,fern,willow}.sale_ledger / sale_line_map / sku_master
                    lake_refined.till_legacy.receipts          (Willow legacy POS, already incl. online)
  Targets           lake_refined.mart.day_goal_{banyan,cedar,maple,lumen,willow}  (wide: one column per store)
  Stock             lake_refined.till_erp.bin_qty / sku_master
                    lake_refined.web_{banyan,cedar,maple}.sku_options, web_{cedar,maple}.bin_levels
                    lake_refined.till_legacy.shelf_book

Data-quality traps included on purpose (the notebook handles each one):
  * sheet-fed dates as dd/mm/yyyy text, amounts as "₹1,23,456.00" text
  * payment trackers / Banyan returns whose dates were already parsed the wrong
    way round (day <-> month swapped) before they reached the lakehouse
  * Lumen jewellery SKUs sold through Banyan's and Maple's online stores
  * Willow's online orders are ALSO in its legacy POS (must not be added twice)
  * ERP bills by a 'sysadmin' user and on a '(retired)' till (test data to drop)
  * sample / packaging / archived SKUs that must be excluded from stock value

Data covers the last --days days up to yesterday (targets to month end).
Usage:  python generate_sample_data_03.py [--days 75] [--seed 7] [--out csv_03]
"""

import argparse
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
SKU_CLASSES = ["apparel", "apparel", "apparel", "footwear", "accessories", "home"]
EXCLUDED_CLASSES = ["sample", "packaging", "internal", "voucher"]


def days_between(a, b):
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def dmy(d):                      # sheet-style text date
    return d.strftime("%d/%m/%Y")


def swapped_iso(d):
    """The date as it lands after a month-first parse of a dd/mm sheet (day<=12 only)."""
    return (date(d.year, d.day, d.month) if d.day <= 12 else d).isoformat()


def rupees(x):                   # Indian-grouped currency text, e.g. ₹1,23,456.00
    s = f"{x:,.2f}"
    whole, frac = s.split(".")
    digits = whole.replace(",", "")
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"₹{whole}.{frac}"


def utc_iso(d):
    local = datetime(d.year, d.month, d.day, random.randint(10, 21), random.randint(0, 59), tzinfo=IST)
    return local.astimezone(timezone.utc).isoformat()


class Builder:
    def __init__(self):
        self.tables = {}

    def add(self, name, rows):
        self.tables.setdefault(name, []).extend(rows)

    # ---- e-commerce schema: catalog + orders ------------------------------
    def ecom(self, schema, makers, days, orders_per_day, avg_ticket, inventory=None,
             options=False, prefix="X"):
        skus = []
        for i in range(1, 61):
            maker = random.choices(list(makers), list(makers.values()))[0]
            skus.append({
                "sku_ref": f"{prefix}{i:04d}", "maker": maker,
                "state_flag": "live" if random.random() > 0.1 else "archived",
                "sku_class": random.choice(SKU_CLASSES) if random.random() > 0.1 else random.choice(EXCLUDED_CLASSES),
            })
        self.add(f"{schema}.sku_master", skus)

        ledger, line_map = [], []
        bill, line = 0, 0
        for d in days:
            for _ in range(random.randint(*orders_per_day)):
                bill += 1
                line += 1
                sku = random.choice(skus)
                ledger.append({"bill_ref": f"{prefix}B{bill:06d}", "posted_at": utc_iso(d),
                               "amt_inr": round(avg_ticket * random.uniform(0.4, 1.8), 2),
                               "line_ref": f"{prefix}L{line:07d}"})
                line_map.append({"line_ref": f"{prefix}L{line:07d}", "sku_ref": sku["sku_ref"]})
        self.add(f"{schema}.sale_ledger", ledger)
        self.add(f"{schema}.sale_line_map", line_map)

        if options:
            opts, bins = [], []
            for s in skus:
                for k in range(random.randint(1, 3)):
                    opt = f"{s['sku_ref']}-{k}"
                    sell = random.choice([999, 1499, 2499, 3999, 5999])
                    opts.append({"opt_ref": opt, "sku_ref": s["sku_ref"],
                                 "web_qty": random.randint(0, 40), "sell_inr": float(sell)})
                    if inventory:
                        bins.append({"opt_ref": opt, "pickable_qty": random.randint(0, 60),
                                     "cost_inr": round(sell * random.uniform(0.35, 0.55), 2),
                                     "opt_sell_inr": float(sell)})
            self.add(f"{schema}.sku_options", opts)
            if inventory:
                self.add(f"{schema}.bin_levels", bins)
        return ledger


def main(days: int, seed: int, out: Path):
    random.seed(seed)
    out.mkdir(parents=True, exist_ok=True)
    yesterday = date.today() - timedelta(days=1)
    start = yesterday - timedelta(days=days - 1)
    span = days_between(start, yesterday)
    next_month = (yesterday.replace(day=28) + timedelta(days=4)).replace(day=1)
    target_span = days_between(start.replace(day=1), next_month - timedelta(days=1))
    b = Builder()

    # ---- Purchases (GRN) ---------------------------------------------------
    for brand, amt_col, scale, as_text in [("banyan", "inv_gross", 450000, True), ("cedar", "inv_net", 150000, False),
                                           ("maple", "gross_inr", 220000, False), ("lumen", "gross_inr", 60000, False)]:
        rows = []
        for d in span:
            if random.random() < 0.35:
                amt = round(scale * random.uniform(0.3, 1.2), 2)
                rows.append({"inv_no": f"PI-{brand[:3].upper()}-{len(rows) + 1:04d}", "inv_dt": dmy(d),
                             amt_col: rupees(amt) if as_text else amt})
        b.add(f"lake_serve.mart.purch_inv_{brand}", rows)

    rows = []
    for d in span:
        if random.random() < 0.4:
            rows.append({"posting_day": dmy(d), "flow_dir": "Receipt", "ledger_net": round(random.uniform(40000, 160000), 2)})
        if random.random() < 0.12:
            rows.append({"posting_day": dmy(d), "flow_dir": random.choice(["Dispatch", "Credit Note"]),
                         "ledger_net": -round(random.uniform(3000, 20000), 2)})
        if random.random() < 0.1:   # internal transfer - neither GRN nor return
            rows.append({"posting_day": dmy(d), "flow_dir": "Transfer", "ledger_net": round(random.uniform(5000, 30000), 2)})
    b.add("lake_refined.mart.willow_stock_movements", rows)

    # ---- Purchase returns ------------------------------------------------
    b.add("lake_serve.mart.debit_notes_banyan", [
        {"dn_no": f"DN-BNY-{i:04d}", "shipped_on": swapped_iso(d),
         "booking_state": random.choices(["Booked", "Draft"], [85, 15])[0],
         "gross_inr": round(random.uniform(5000, 45000), 2)}
        for i, d in enumerate([d for d in span if random.random() < 0.2], 1)])
    for brand, scale in [("cedar", 12000), ("maple", 15000), ("lumen", 5000)]:
        b.add(f"lake_serve.mart.debit_notes_{brand}", [
            {"dn_no": f"DN-{brand[:3].upper()}-{i:04d}", "debit_dt": dmy(d),
             "gross_inr": round(scale * random.uniform(0.3, 1.5), 2)}
            for i, d in enumerate([d for d in span if random.random() < 0.15], 1)])

    # ---- Payments --------------------------------------------------------
    trackers = {
        "banyan": ("paid_dt", "spend_head", "Vendor Settlement", True),
        "cedar":  ("paid_dt", "spend_head", "Vendor Settlement", True),
        "maple":  ("paid_dt", "narration_txt", "Vendor Pay", True),
        "willow": ("settled_dt", "cost_head", "Supplier Remit", False),
    }
    others = ["Rent", "Salary", "Electricity", "Marketing", "Freight", ""]
    for brand, (dcol, ccol, vendor_label, swapped) in trackers.items():
        rows = []
        for d in span:
            for _ in range(random.randint(0, 3)):
                is_vendor = random.random() < 0.55
                amt = round(random.uniform(20000, 180000) if is_vendor else random.uniform(2000, 60000), 2)
                rows.append({dcol: swapped_iso(d) if swapped else dmy(d),
                             "amt_inr": f"{amt:,.2f}" if random.random() < 0.3 else amt,
                             ccol: vendor_label if is_vendor else random.choice(others),
                             "state_flag": random.choices(["Paid", "Pending"], [88, 12])[0]})
        b.add(f"lake_serve.mart.outflow_{brand}", rows)

    # ---- Sales -----------------------------------------------------------
    erp = []
    for d in span:
        for _ in range(random.randint(25, 45)):
            t = datetime(d.year, d.month, d.day, random.randint(10, 21), random.randint(0, 59))
            till = random.choices(["Bayfront Till 1", "Bayfront Till 2", "Bayfront Till 3 (retired)"], [48, 48, 4])[0]
            erp.append({"bill_no": f"ERP{len(erp) + 1:07d}", "billed_at": t.strftime("%Y-%m-%d %H:%M:%S"),
                        "collected_inr": round(random.uniform(800, 18000), 2),
                        "till_user": random.choices(["cashier01", "cashier02", "sysadmin"], [48, 48, 4])[0],
                        "till_label": till})
    b.add("lake_refined.till_erp.bill_headers", erp)

    b.ecom("lake_refined.web_banyan", {"Banyan Studio": 70, "Banyan Basics": 22, "Lumen Jewels": 8},
           span, (20, 40), 3500, inventory=False, options=True, prefix="BN")
    b.ecom("lake_refined.web_maple", {"Maple House": 85, "Lumen Jewels": 15},
           span, (15, 30), 2800, inventory=True, options=True, prefix="MP")
    b.ecom("lake_refined.web_cedar", {"Cedar & Co": 100}, span, (10, 22), 2200, inventory=True, options=True, prefix="CD")
    b.ecom("lake_refined.web_fern", {"Fern Living": 100}, span, (3, 8), 1800, prefix="FN")
    willow_online = b.ecom("lake_refined.web_willow", {"Willow Crafts": 100}, span, (4, 10), 1600, prefix="WL")

    receipts = []
    for d in span:                       # store walk-ins
        for _ in range(random.randint(20, 35)):
            receipts.append({"inv_no": f"WR{len(receipts) + 1:07d}", "inv_dt": d.isoformat(),
                             "amt_inr": round(random.uniform(500, 6000), 2),
                             "void_flag": "Y" if random.random() < 0.03 else "N"})
    for o in willow_online:              # online orders are ALSO billed in the legacy POS
        d = datetime.fromisoformat(o["posted_at"]).astimezone(IST).date()
        receipts.append({"inv_no": f"WR{len(receipts) + 1:07d}", "inv_dt": d.isoformat(),
                         "amt_inr": o["amt_inr"], "void_flag": "N"})
    b.add("lake_refined.till_legacy.receipts", receipts)

    # ---- Targets (wide: one column per store) -----------------------------
    goal_cols = {
        "banyan": {"Downtown": 60000, "Harbor": 45000, "Hillview": 35000, "Lakeside": 40000,
                   "Riverside": 30000, "Bayfront": 230000, "Online": 95000},
        "cedar":  {"Online": 36000, "Fern": 9000},
        "maple":  {"Downtown": 18000, "Harbor": 12000, "Online": 40000},
        "lumen":  {"Online": 11000},
        "willow": {"Main Store": 75000},
    }
    for brand, cols in goal_cols.items():
        b.add(f"lake_refined.mart.day_goal_{brand}", [
            {"goal_day": d.isoformat(),
             **{c: round(v * random.uniform(0.9, 1.15) * (1.25 if d.weekday() >= 5 else 1), 2) for c, v in cols.items()}}
            for d in target_span])

    # ---- Stock -----------------------------------------------------------
    erp_skus = [{"id": i, "mrp_inr": float(random.choice([799, 1299, 1999, 2999, 4999])),
                 "std_cost_inr": 0.0} for i in range(1, 301)]
    for s in erp_skus:
        s["std_cost_inr"] = round(s["mrp_inr"] * random.uniform(0.35, 0.5), 2)
    b.add("lake_refined.till_erp.sku_master", erp_skus)
    b.add("lake_refined.till_erp.bin_qty", [
        {"sku_ref": s["id"], "bin_label": random.choices(["STORE/FLOOR", "STORE/BACK", "WEB/WH", "IN-TRANSIT"], [55, 30, 10, 5])[0],
         "pickable_qty": random.randint(-2, 40)} for s in erp_skus for _ in range(random.randint(1, 2))])
    b.add("lake_refined.till_legacy.shelf_book", [
        {"item_code": f"WS{i:05d}", "onhand_qty": random.randint(0, 50),
         "cost_rate": round(c := random.uniform(150, 1800), 2), "sell_rate": round(c * random.uniform(1.6, 2.4), 2)}
        for i in range(1, 401)])

    for name, rows in sorted(b.tables.items()):
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
        print(f"{name:<52} {len(rows):>6} rows")
    print(f"\nSales data {start} -> {yesterday}; targets to {target_span[-1]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=75)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "csv_03")
    a = ap.parse_args()
    main(a.days, a.seed, a.out)
