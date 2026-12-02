"""Pipeline integration and unit tests."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crm_pipeline import WAREHOUSE_PATH, RAW_DIR
from crm_pipeline.generate import build, write_batches
from crm_pipeline.ingest import connect, create_raw_tables, ingest_all, load_batch
from crm_pipeline.transform import transform


# ---------- generation tests ----------

def test_generate_produces_all_tables():
    tables = build(seed=42)
    expected = {"users", "accounts", "contacts", "deals", "deal_stage_events", "activities", "marketing_spend"}
    assert set(tables.keys()) == expected


def test_generate_has_dirty_data():
    t = build(seed=7)
    # segment labels should include messy variants
    segs = set(t["accounts"]["segment"].dropna().str.strip().str.upper())
    assert len(segs) > 3, f"Expected dirty segment labels, got {segs}"

    # some deals should have null owners
    assert t["deals"]["owner_id"].isna().sum() > 0

    # some deals should have closed_at before created_at
    closed = t["deals"].dropna(subset=["closed_at"])
    bad = closed[closed["closed_at"] < closed["created_at"]]
    assert len(bad) > 0, "Expected some impossible dates"


# ---------- ingestion tests ----------

@pytest.fixture
def fresh_db(tmp_path):
    db = tmp_path / "test.db"
    con = connect(db)
    create_raw_tables(con)
    return con, db


def test_ingest_idempotent(tmp_path):
    raw = tmp_path / "raw"
    write_batches(out_dir=raw, seed=99)
    db = tmp_path / "test.db"

    counts_1 = ingest_all(raw_dir=raw, db_path=db)
    con = sqlite3.connect(db)
    n1 = con.execute("SELECT COUNT(*) FROM raw_deals").fetchone()[0]

    # ingest same batches again
    counts_2 = ingest_all(raw_dir=raw, db_path=db)
    n2 = con.execute("SELECT COUNT(*) FROM raw_deals").fetchone()[0]
    con.close()

    assert n1 == n2, f"Idempotency violated: {n1} vs {n2}"
    # second run should skip everything (file hash unchanged)
    for batch, tables in counts_2.items():
        for tbl, cnt in tables.items():
            assert cnt == 0, f"Re-ingested {cnt} rows for {batch}/{tbl}"


# ---------- transform + DQ tests ----------

def test_full_pipeline_dq(tmp_path):
    raw = tmp_path / "raw"
    db = tmp_path / "test.db"
    write_batches(out_dir=raw, seed=7)
    ingest_all(raw_dir=raw, db_path=db)
    dq = transform(db_path=db)

    fails = [r for r in dq if r["status"] == "FAIL"]
    assert len(fails) == 0, f"DQ failures: {fails}"


def test_staging_deduplicates_accounts(tmp_path):
    raw = tmp_path / "raw"
    db = tmp_path / "test.db"
    write_batches(out_dir=raw, seed=7)
    ingest_all(raw_dir=raw, db_path=db)
    transform(db_path=db)

    con = sqlite3.connect(db)
    raw_n = con.execute("SELECT COUNT(*) FROM raw_accounts").fetchone()[0]
    stg_n = con.execute("SELECT COUNT(*) FROM stg_accounts").fetchone()[0]
    con.close()
    assert stg_n < raw_n, f"Staging should deduplicate: raw={raw_n} stg={stg_n}"


def test_stage_history_scd2(tmp_path):
    raw = tmp_path / "raw"
    db = tmp_path / "test.db"
    write_batches(out_dir=raw, seed=7)
    ingest_all(raw_dir=raw, db_path=db)
    transform(db_path=db)

    con = sqlite3.connect(db)
    # every deal should have exactly one current row
    multi = con.execute("""
        SELECT deal_id, COUNT(*) c FROM stg_deal_stage_history
        WHERE is_current = 1 GROUP BY deal_id HAVING c > 1
    """).fetchall()
    con.close()
    assert len(multi) == 0, f"{len(multi)} deals have multiple current stages"


def test_conversion_funnel_monotonic(tmp_path):
    raw = tmp_path / "raw"
    db = tmp_path / "test.db"
    write_batches(out_dir=raw, seed=7)
    ingest_all(raw_dir=raw, db_path=db)
    transform(db_path=db)

    con = sqlite3.connect(db)
    rows = con.execute("SELECT stage, deals_reached FROM fact_stage_conversions ORDER BY rowid").fetchall()
    con.close()
    counts = [r[1] for r in rows]
    for i in range(1, len(counts)):
        assert counts[i] <= counts[i - 1], f"Funnel not monotonic at stage {rows[i][0]}: {counts}"
