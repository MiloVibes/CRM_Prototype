"""Idempotent, incremental load of raw CSV batches into the warehouse `raw_*` tables.

Design:
  * every raw column is stored as TEXT, exactly as delivered (cleaning is staging's job)
  * each table has a natural primary key -> re-delivered rows upsert, never duplicate
  * `deals` only accepts a row if it is at least as new as the stored one (late-arriving
    older updates cannot overwrite newer state)
  * `_ingest_log` stores a content hash per file, so unchanged files are skipped
"""

from __future__ import annotations

import csv
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import RAW_DIR, WAREHOUSE_PATH

# table -> (columns, primary key columns)
RAW_TABLES: dict[str, tuple[list[str], list[str]]] = {
    "users": (["user_id", "full_name", "region", "team", "hired_on"], ["user_id"]),
    "accounts": (["account_id", "account_name", "industry", "segment", "owner_id", "created_at"], ["account_id"]),
    "contacts": (["contact_id", "account_id", "first_name", "last_name", "email", "title", "created_at"], ["contact_id"]),
    "deals": (["deal_id", "account_id", "owner_id", "lead_source", "amount", "stage", "created_at",
               "expected_close_date", "closed_at", "updated_at"], ["deal_id"]),
    "deal_stage_events": (["event_id", "deal_id", "stage", "changed_at"], ["event_id"]),
    "activities": (["activity_id", "deal_id", "contact_id", "owner_id", "activity_type", "occurred_at"], ["activity_id"]),
    "marketing_spend": (["month", "lead_source", "spend"], ["month", "lead_source"]),
}


def connect(path: Path = WAREHOUSE_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def create_raw_tables(con: sqlite3.Connection) -> None:
    for table, (cols, pk) in RAW_TABLES.items():
        col_sql = ", ".join(f'"{c}" TEXT' for c in cols)
        con.execute(
            f'CREATE TABLE IF NOT EXISTS raw_{table} ({col_sql}, _batch_id TEXT, _loaded_at TEXT, '
            f'PRIMARY KEY ({", ".join(pk)}))'
        )
    con.execute("CREATE TABLE IF NOT EXISTS _ingest_log (batch_id TEXT, table_name TEXT, file_hash TEXT, "
                "rows_read INTEGER, rows_loaded INTEGER, loaded_at TEXT, PRIMARY KEY (batch_id, table_name))")


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _upsert_sql(table: str) -> str:
    cols, pk = RAW_TABLES[table]
    all_cols = cols + ["_batch_id", "_loaded_at"]
    placeholders = ", ".join("?" for _ in all_cols)
    updates = ", ".join(f'"{c}"=excluded."{c}"' for c in all_cols if c not in pk)
    guard = ""
    if table == "deals":  # never let an older update clobber newer state
        guard = " WHERE excluded.updated_at >= raw_deals.updated_at"
    return (f'INSERT INTO raw_{table} ({", ".join(chr(34) + c + chr(34) for c in all_cols)}) VALUES ({placeholders}) '
            f'ON CONFLICT ({", ".join(pk)}) DO UPDATE SET {updates}{guard}')


def load_batch(con: sqlite3.Connection, batch_dir: Path) -> dict[str, int]:
    batch_id = batch_dir.name
    loaded: dict[str, int] = {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for table, (cols, _pk) in RAW_TABLES.items():
        f = batch_dir / f"{table}.csv"
        if not f.exists():
            continue
        h = _file_hash(f)
        prior = con.execute("SELECT file_hash FROM _ingest_log WHERE batch_id=? AND table_name=?",
                            (batch_id, table)).fetchone()
        if prior and prior[0] == h:
            loaded[table] = 0  # unchanged file, skip
            continue
        with f.open(newline="", encoding="utf-8") as fh:
            rows = [[(r[c] if r[c] != "" else None) for c in cols] + [batch_id, now] for r in csv.DictReader(fh)]
        con.executemany(_upsert_sql(table), rows)
        con.execute("INSERT OR REPLACE INTO _ingest_log VALUES (?,?,?,?,?,?)",
                    (batch_id, table, h, len(rows), len(rows), now))
        loaded[table] = len(rows)
    con.commit()
    return loaded


def ingest_all(raw_dir: Path = RAW_DIR, db_path: Path = WAREHOUSE_PATH) -> dict[str, dict[str, int]]:
    con = connect(db_path)
    try:
        create_raw_tables(con)
        results = {}
        for batch in sorted(p for p in raw_dir.iterdir() if p.is_dir()):
            results[batch.name] = load_batch(con, batch)
        return results
    finally:
        con.close()


if __name__ == "__main__":
    for b, r in ingest_all().items():
        print(b, r)
