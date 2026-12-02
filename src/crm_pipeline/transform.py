"""Run the SQL transformation layers in dependency order and produce a DQ report."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from . import SQL_DIR, WAREHOUSE_PATH, REPORTS_DIR

STAGING_ORDER = [
    "stg_users",
    "stg_accounts",
    "stg_contacts",
    "stg_deals",
    "stg_deal_stage_events",
    "stg_activities",
    "stg_marketing_spend",
]

MARTS_ORDER = [
    "dim_date",
    "dim_accounts",
    "fact_deals",
    "fact_pipeline_snapshot",
    "fact_stage_conversions",
    "fact_rep_performance",
    "fact_lead_source_roi",
]


def run_sql_file(con: sqlite3.Connection, path: Path) -> None:
    sql = path.read_text()
    con.executescript(sql)


def run_dq_checks(con: sqlite3.Connection) -> list[dict]:
    sql = (SQL_DIR / "data_quality.sql").read_text()
    results = []
    for stmt in sql.split(";"):
        stmt = stmt.strip()
        if not stmt:
            continue
        try:
            rows = con.execute(stmt).fetchall()
            for r in rows:
                results.append({"check": r[0], "status": r[1], "detail": r[2]})
        except Exception as e:
            results.append({"check": "ERROR", "status": "FAIL", "detail": str(e)})
    return results


def transform(db_path: Path = WAREHOUSE_PATH) -> list[dict]:
    con = sqlite3.connect(db_path)
    try:
        for name in STAGING_ORDER:
            run_sql_file(con, SQL_DIR / "staging" / f"{name}.sql")
        for name in MARTS_ORDER:
            run_sql_file(con, SQL_DIR / "marts" / f"{name}.sql")
        con.commit()
        dq = run_dq_checks(con)

        # write DQ report
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        with open(REPORTS_DIR / "data_quality.txt", "w") as f:
            f.write("DATA QUALITY REPORT\n")
            f.write("=" * 60 + "\n")
            for r in dq:
                f.write(f"[{r['status']:4s}] {r['check']}: {r['detail']}\n")
            passes = sum(1 for r in dq if r["status"] == "PASS")
            warns = sum(1 for r in dq if r["status"] == "WARN")
            fails = sum(1 for r in dq if r["status"] == "FAIL")
            f.write("=" * 60 + "\n")
            f.write(f"PASS: {passes}  WARN: {warns}  FAIL: {fails}\n")
        return dq
    finally:
        con.close()


if __name__ == "__main__":
    for r in transform():
        print(f"[{r['status']:4s}] {r['check']}: {r['detail']}")
