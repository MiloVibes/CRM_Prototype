"""Anomaly detection engine.

Runs the anomaly detection SQL queries against the warehouse and returns
structured alerts with severity classification.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from . import SQL_DIR, WAREHOUSE_PATH


SEVERITY_ORDER = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}


def run_anomaly_detection(db_path: Path = WAREHOUSE_PATH) -> list[dict]:
    """Execute anomaly detection queries and return sorted results.

    Returns:
        List of dicts, each with keys:
            category, title, detail, affected_entity,
            metric_value, baseline_value, severity
    """
    sql_path = SQL_DIR / "anomaly_detection.sql"
    if not sql_path.exists():
        return []

    sql = sql_path.read_text()
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    anomalies: list[dict] = []

    for stmt in sql.split(";"):
        stmt = stmt.strip()
        if not stmt or stmt.startswith("--"):
            # skip pure comment blocks
            lines = [l.strip() for l in stmt.split("\n") if l.strip() and not l.strip().startswith("--")]
            if not lines:
                continue

        try:
            rows = con.execute(stmt).fetchall()
            for row in rows:
                anomalies.append(dict(row))
        except Exception:
            # Skip malformed or empty statements
            pass

    con.close()

    # Sort: CRITICAL first, then WARNING, then INFO
    anomalies.sort(key=lambda a: SEVERITY_ORDER.get(a.get("severity", "INFO"), 9))

    return anomalies


def export_anomalies(db_path: Path = WAREHOUSE_PATH) -> list[dict]:
    """Public API: return serializable anomaly data for the dashboard."""
    return run_anomaly_detection(db_path)


def anomaly_summary(anomalies: list[dict]) -> dict:
    """Return counts by severity for quick reporting."""
    counts = {"CRITICAL": 0, "WARNING": 0, "INFO": 0}
    for a in anomalies:
        sev = a.get("severity", "INFO")
        counts[sev] = counts.get(sev, 0) + 1
    counts["total"] = len(anomalies)
    return counts


if __name__ == "__main__":
    results = run_anomaly_detection()
    summary = anomaly_summary(results)
    print(f"Anomaly Detection: {summary['total']} alerts")
    print(f"  CRITICAL: {summary['CRITICAL']}")
    print(f"  WARNING:  {summary['WARNING']}")
    print(f"  INFO:     {summary['INFO']}")
    print()
    for a in results:
        icon = {"CRITICAL": "🔴", "WARNING": "🟡", "INFO": "🔵"}.get(a["severity"], "⚪")
        print(f"  {icon} [{a['severity']}] {a['title']}")
