"""
Generate fictional source tables for notebook 02 (HR headcount change report)
as CSV files. Each file is named after the Lakehouse table it should become:

    csv_02/lake_serve.mart.staff_roster_bny.csv      -> lake_serve.mart.staff_roster_bny
    csv_02/lake_serve.mart.staff_roster_cdr.csv      -> lake_serve.mart.staff_roster_cdr
    csv_02/lake_serve.mart.staff_roster_mpl.csv      -> lake_serve.mart.staff_roster_mpl
    csv_02/lake_serve.mart.roster_snapshot_hist.csv  -> lake_serve.mart.roster_snapshot_hist

What the data deliberately contains, so every part of the notebook has work to do:
  * Each entity's roster uses DIFFERENT column headers for the same field
    ("Staff Code" vs "StaffCd", "Civil Status" vs the typo "Civl Status",
    a "Row #" column, ...), exactly what RENAME_MAP / clean_columns() fix.
  * The MPL table carries two sub-entities in its own "Legal Company" column.
  * Staff codes are reused across entities (E1001 exists in BNY and CDR), so
    only the composite key (LegalCo, StaffCode) identifies a person.
  * Stray spaces around text keys and one duplicated employee row.
  * A previous snapshot that differs from today: some joiners, some leavers
    and a department move, so the "changes since last report" section fills up.

Usage:  python generate_sample_data_02.py [--seed 7] [--out csv_02]
"""

import argparse
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

LOCATIONS = ["DOWNTOWN", "HARBOR", "HILLVIEW", "LAKESIDE", "RIVERSIDE", "HEAD OFFICE", "WAREHOUSE"]
GRADES = ["INTERN", "ANALYST", "SENIOR ANALYST", "TEAM LEAD", "LEAD II", "PRINCIPAL", "HEAD", "DIRECTOR", "VP"]
GRADE_WEIGHTS = [6, 30, 20, 14, 8, 6, 4, 2, 1]
BIZ_UNITS = ["RETAIL OPS", "MERCHANDISING", "FINANCE", "HR", "SUPPLY CHAIN", "MARKETING", "TECHNOLOGY"]
EMP_TYPES = ["PERMANENT", "CONTRACT", "PROBATION"]
FIRST = ["Asha", "Ravi", "Meera", "Karan", "Divya", "Arjun", "Nisha", "Vikram", "Priya", "Rahul",
         "Sneha", "Aditya", "Kavya", "Rohan", "Isha", "Manoj", "Lakshmi", "Suresh", "Anita", "Deepak"]
LAST = ["Iyer", "Sharma", "Nair", "Reddy", "Menon", "Rao", "Patel", "Gupta", "Pillai", "Das"]

# Per-entity source headers: canonical field -> header used in that entity's sheet
HEADERS = {
    "BNY": {"code": "Staff Code", "name": "Staff Full Name", "civil": "Civil Status",
            "confirmed": "Confirmed On", "row": None, "legal": None},
    "CDR": {"code": "StaffCd", "name": "Staff Nm", "civil": "Civl Status",
            "confirmed": "Confirm Dt", "row": "Row #", "legal": None},
    "MPL": {"code": "Staff Code", "name": "Staff Full Name", "civil": "Civil Status",
            "confirmed": "Confirmed On", "row": None, "legal": "Legal Company"},
}
SIZES = {"BNY": 70, "CDR": 45, "MPL - MAPLE": 35, "MPL - WILLOW": 25}


def person(entity, code):
    grade = random.choices(GRADES, GRADE_WEIGHTS)[0]
    joined = date.today() - timedelta(days=random.randint(40, 2500))
    return {
        "entity": entity, "code": code,
        "name": f"{random.choice(FIRST)} {random.choice(LAST)}",
        "grade": grade,
        "unit": random.choice(BIZ_UNITS),
        "site": "HEAD OFFICE" if grade in ("DIRECTOR", "VP") else random.choice(LOCATIONS),
        "type": random.choices(EMP_TYPES, [80, 12, 8])[0],
        "civil": random.choice(["Single", "Married"]),
        "confirmed": (joined + timedelta(days=180)).strftime("%d-%m-%Y"),
    }


def messy(v):
    """Add stray spaces to some text values (the notebook trims them)."""
    return f" {v}" if random.random() < 0.05 else (f"{v} " if random.random() < 0.05 else v)


def to_source_rows(people, src):
    h = HEADERS[src]
    rows = []
    for i, p in enumerate(people, 1):
        r = {}
        if h["row"]:
            r[h["row"]] = i
        if h["legal"]:
            r[h["legal"]] = messy(p["entity"])
        r[h["code"]] = p["code"]
        r[h["name"]] = p["name"]
        r["Grade"] = messy(p["grade"])
        r["Business Unit"] = messy(p["unit"])
        r["Work Site"] = messy(p["site"])
        r["Employment Type"] = p["type"]
        r[h["civil"]] = p["civil"]
        r[h["confirmed"]] = p["confirmed"]
        rows.append(r)
    return rows


def main(seed: int, out: Path):
    random.seed(seed)
    out.mkdir(parents=True, exist_ok=True)

    # Previous state (what people saw in the last report)
    previous = {}
    for entity, n in SIZES.items():
        # Codes restart at E1001 in every entity -> composite key matters
        previous[entity] = [person(entity, f"E{1000 + i}") for i in range(1, n + 1)]

    # Today's state: some leavers, some joiners, a couple of department moves
    current = {}
    for entity, staff in previous.items():
        stay = [dict(p) for p in staff if random.random() > 0.06]
        next_code = 1001 + len(staff)
        for _ in range(random.randint(1, 5)):
            stay.append(person(entity, f"E{next_code}"))
            next_code += 1
        for p in random.sample(stay, k=min(2, len(stay))):
            p["unit"] = random.choice([u for u in BIZ_UNITS if u != p["unit"]])
        current[entity] = stay

    tables = {
        "lake_serve.mart.staff_roster_bny": to_source_rows(current["BNY"], "BNY"),
        "lake_serve.mart.staff_roster_cdr": to_source_rows(current["CDR"], "CDR"),
        "lake_serve.mart.staff_roster_mpl": to_source_rows(
            current["MPL - MAPLE"] + current["MPL - WILLOW"], "MPL"),
    }
    # One duplicated employee row (re-keyed sheet) -> removed by dropDuplicates
    tables["lake_serve.mart.staff_roster_bny"].append(dict(tables["lake_serve.mart.staff_roster_bny"][3]))

    captured = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    tables["lake_serve.mart.roster_snapshot_hist"] = [
        {"StaffCode": p["code"], "LegalCo": p["entity"], "StaffName": p["name"], "Grade": p["grade"],
         "BizUnit": p["unit"], "Worksite": p["site"], "captured_at": captured}
        for staff in previous.values() for p in staff
    ]

    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
        print(f"{name:<44} {len(rows):>5} rows")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "csv_02")
    a = ap.parse_args()
    main(a.seed, a.out)
