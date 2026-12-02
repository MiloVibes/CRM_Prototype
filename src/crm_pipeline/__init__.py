"""CRM revenue intelligence pipeline."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
WAREHOUSE_PATH = DATA_DIR / "warehouse.db"
SQL_DIR = ROOT / "sql"
REPORTS_DIR = ROOT / "reports"

# Pipeline "today". Fixed so results are reproducible.
AS_OF_DATE = "2026-11-30"

STAGES = ["Lead", "Qualified", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]
