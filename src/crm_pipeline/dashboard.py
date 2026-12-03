"""Export mart data and generate a self-contained HTML dashboard."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import WAREHOUSE_PATH, REPORTS_DIR, SQL_DIR
from .lineage import export_lineage
from .anomalies import export_anomalies, anomaly_summary


def _query(con: sqlite3.Connection, sql: str) -> list[dict]:
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute(sql).fetchall()]


def export_dashboard_data(db_path: Path = WAREHOUSE_PATH) -> dict:
    from datetime import datetime
    con = sqlite3.connect(db_path)
    data = {"generated_at": datetime.now().strftime("%Y-%m-%d %H:%M")}

    # KPIs
    kpis = _query(con, """
        SELECT
            COUNT(*) AS total_deals,
            SUM(CASE WHEN deal_status='Won' THEN 1 ELSE 0 END) AS won,
            SUM(CASE WHEN deal_status='Lost' THEN 1 ELSE 0 END) AS lost,
            SUM(CASE WHEN deal_status='Open' THEN 1 ELSE 0 END) AS open_deals,
            ROUND(100.0 * SUM(CASE WHEN deal_status='Won' THEN 1 ELSE 0 END)
                / NULLIF(SUM(CASE WHEN deal_status IN ('Won','Lost') THEN 1 END),0),1) AS win_rate,
            COALESCE(SUM(CASE WHEN deal_status='Won' THEN amount END),0) AS total_revenue,
            ROUND(AVG(CASE WHEN deal_status='Won' THEN cycle_days END),1) AS avg_cycle,
            SUM(is_stalled) AS stalled,
            COALESCE(SUM(CASE WHEN deal_status='Open' THEN amount END),0) AS open_pipeline
        FROM fact_deals
    """)[0]
    data["kpis"] = kpis

    # Pipeline by stage
    data["pipeline_by_stage"] = _query(con, """
        SELECT current_stage AS stage,
               COUNT(*) AS deals,
               COALESCE(SUM(amount),0) AS value
        FROM fact_deals
        WHERE deal_status = 'Open'
        GROUP BY current_stage
        ORDER BY CASE current_stage
            WHEN 'Lead' THEN 1 WHEN 'Qualified' THEN 2
            WHEN 'Proposal' THEN 3 WHEN 'Negotiation' THEN 4 END
    """)

    # Conversion funnel
    data["conversions"] = _query(con, "SELECT * FROM fact_stage_conversions")

    # Win rate by source
    data["source_roi"] = _query(con, "SELECT * FROM fact_lead_source_roi ORDER BY total_won_revenue DESC")

    # Rep leaderboard
    data["reps"] = _query(con, """
        SELECT * FROM fact_rep_performance ORDER BY total_won_revenue DESC LIMIT 14
    """)

    # Revenue by month
    data["revenue_by_month"] = _query(con, """
        SELECT STRFTIME('%Y-%m', closed_date) AS month,
               SUM(amount) AS revenue,
               COUNT(*) AS deals
        FROM fact_deals
        WHERE deal_status = 'Won' AND closed_date IS NOT NULL
        GROUP BY month ORDER BY month
    """)

    # Pipeline over time (from snapshots)
    data["pipeline_over_time"] = _query(con, """
        SELECT snapshot_date, SUM(amount) AS pipeline_value, COUNT(*) AS deal_count
        FROM fact_pipeline_snapshot
        GROUP BY snapshot_date ORDER BY snapshot_date
    """)

    # Win rate by segment
    data["segment"] = _query(con, """
        SELECT segment,
               COUNT(*) AS deals,
               SUM(CASE WHEN deal_status='Won' THEN 1 ELSE 0 END) AS won,
               ROUND(100.0 * SUM(CASE WHEN deal_status='Won' THEN 1 ELSE 0 END)
                   / NULLIF(SUM(CASE WHEN deal_status IN ('Won','Lost') THEN 1 END),0),1) AS win_rate,
               COALESCE(SUM(CASE WHEN deal_status='Won' THEN amount END),0) AS revenue
        FROM fact_deals GROUP BY segment ORDER BY revenue DESC
    """)

    # DQ summary
    dq_path = REPORTS_DIR / "data_quality.txt"
    data["dq_report"] = dq_path.read_text() if dq_path.exists() else "No DQ report found."

    con.close()

    # Column-level lineage
    data["lineage"] = export_lineage(SQL_DIR)

    # Anomaly detection
    data["anomalies"] = export_anomalies(db_path)

    return data


DASHBOARD_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CRM Revenue Intelligence Dashboard</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.4/chart.umd.min.js"></script>
<style>
:root {
  --bg: #0f1117; --surface: #1a1d27; --border: #2a2d3a;
  --text: #e4e4e7; --muted: #9ca3af; --accent: #6366f1;
  --green: #22c55e; --red: #ef4444; --yellow: #eab308; --blue: #3b82f6;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, system-ui, sans-serif; background: var(--bg); color: var(--text); padding: 24px; }
h1 { font-size: 1.5rem; margin-bottom: 4px; }
.subtitle { color: var(--muted); font-size: 0.85rem; margin-bottom: 24px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin-bottom: 28px; }
.kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 18px; }
.kpi .label { color: var(--muted); font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.05em; }
.kpi .value { font-size: 1.6rem; font-weight: 700; margin-top: 4px; }
.kpi .value.green { color: var(--green); } .kpi .value.red { color: var(--red); }
.kpi .value.blue { color: var(--blue); } .kpi .value.yellow { color: var(--yellow); }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 18px; }
@media (max-width: 800px) { .grid { grid-template-columns: 1fr; } }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 20px; }
.card h2 { font-size: 0.95rem; margin-bottom: 14px; color: var(--muted); }
.full { grid-column: 1 / -1; }
table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
th { text-align: left; color: var(--muted); font-weight: 600; padding: 6px 8px; border-bottom: 1px solid var(--border); }
td { padding: 6px 8px; border-bottom: 1px solid var(--border); }
tr:hover td { background: rgba(99,102,241,0.07); }
.dq { white-space: pre-wrap; font-family: monospace; font-size: 0.78rem; color: var(--muted); }
canvas { max-height: 300px; }
</style>
</head>
<body>
<h1>CRM Revenue Intelligence</h1>
<p class="subtitle">Pipeline analytics &middot; Data as of 2026-11-30</p>

<div class="kpis" id="kpis"></div>

<div class="grid">
  <div class="card"><h2>Monthly Won Revenue</h2><canvas id="revenueChart"></canvas></div>
  <div class="card"><h2>Pipeline Value Over Time</h2><canvas id="pipelineChart"></canvas></div>
  <div class="card"><h2>Pipeline by Stage (Open Deals)</h2><canvas id="stageChart"></canvas></div>
  <div class="card"><h2>Funnel Conversion Rates</h2><canvas id="funnelChart"></canvas></div>
  <div class="card"><h2>Win Rate by Lead Source</h2><canvas id="sourceChart"></canvas></div>
  <div class="card"><h2>Revenue by Segment</h2><canvas id="segmentChart"></canvas></div>
  <div class="card full"><h2>Rep Leaderboard</h2><div id="repTable"></div></div>
  <div class="card full"><h2>Lead Source ROI</h2><div id="sourceTable"></div></div>
  <div class="card full"><h2>Data Quality Report</h2><div class="dq" id="dq"></div></div>
</div>

<script>
const D = __DATA__;
const fmt = n => n >= 1e6 ? '$' + (n/1e6).toFixed(1) + 'M' : n >= 1e3 ? '$' + (n/1e3).toFixed(0) + 'K' : '$' + n;
const pct = n => n != null ? n + '%' : '—';

// KPIs
const k = D.kpis;
const kpis = [
  {label:'Total Revenue', value: fmt(k.total_revenue), cls:'green'},
  {label:'Open Pipeline', value: fmt(k.open_pipeline), cls:'blue'},
  {label:'Win Rate', value: pct(k.win_rate), cls:'green'},
  {label:'Avg Cycle (days)', value: k.avg_cycle, cls:''},
  {label:'Deals Won', value: k.won, cls:'green'},
  {label:'Deals Lost', value: k.lost, cls:'red'},
  {label:'Open Deals', value: k.open_deals, cls:'blue'},
  {label:'Stalled Deals', value: k.stalled, cls:'yellow'},
];
document.getElementById('kpis').innerHTML = kpis.map(k =>
  `<div class="kpi"><div class="label">${k.label}</div><div class="value ${k.cls}">${k.value}</div></div>`
).join('');

const colors = ['#6366f1','#22c55e','#3b82f6','#eab308','#ef4444','#f97316','#8b5cf6','#ec4899'];
const chartOpts = { responsive: true, plugins: { legend: { labels: { color: '#9ca3af' } } },
  scales: { x: { ticks: { color: '#9ca3af' }, grid: { color: '#2a2d3a' } },
            y: { ticks: { color: '#9ca3af' }, grid: { color: '#2a2d3a' } } } };

// Revenue by month
new Chart(document.getElementById('revenueChart'), {
  type: 'bar', data: {
    labels: D.revenue_by_month.map(r => r.month),
    datasets: [{ label: 'Revenue', data: D.revenue_by_month.map(r => r.revenue), backgroundColor: '#6366f1' }]
  }, options: { ...chartOpts, plugins: { ...chartOpts.plugins, legend: { display: false } } }
});

// Pipeline over time
new Chart(document.getElementById('pipelineChart'), {
  type: 'line', data: {
    labels: D.pipeline_over_time.map(r => r.snapshot_date),
    datasets: [{ label: 'Pipeline $', data: D.pipeline_over_time.map(r => r.pipeline_value),
      borderColor: '#3b82f6', backgroundColor: 'rgba(59,130,246,0.1)', fill: true, tension: 0.3 }]
  }, options: { ...chartOpts, plugins: { ...chartOpts.plugins, legend: { display: false } } }
});

// Stage
new Chart(document.getElementById('stageChart'), {
  type: 'bar', data: {
    labels: D.pipeline_by_stage.map(r => r.stage),
    datasets: [
      { label: 'Deal Count', data: D.pipeline_by_stage.map(r => r.deals), backgroundColor: '#6366f1', yAxisID: 'y' },
      { label: 'Value ($)', data: D.pipeline_by_stage.map(r => r.value), backgroundColor: '#22c55e', yAxisID: 'y1' }
    ]
  }, options: { ...chartOpts, scales: { ...chartOpts.scales,
    y1: { position: 'right', ticks: { color: '#9ca3af' }, grid: { display: false } } } }
});

// Funnel
new Chart(document.getElementById('funnelChart'), {
  type: 'bar', data: {
    labels: D.conversions.map(r => r.stage),
    datasets: [{ label: 'Deals Reached', data: D.conversions.map(r => r.deals_reached), backgroundColor: colors }]
  }, options: { ...chartOpts, indexAxis: 'y', plugins: { ...chartOpts.plugins, legend: { display: false } } }
});

// Source win rate
new Chart(document.getElementById('sourceChart'), {
  type: 'bar', data: {
    labels: D.source_roi.map(r => r.lead_source),
    datasets: [{ label: 'Win Rate %', data: D.source_roi.map(r => r.win_rate_pct), backgroundColor: colors }]
  }, options: { ...chartOpts, plugins: { ...chartOpts.plugins, legend: { display: false } } }
});

// Segment
new Chart(document.getElementById('segmentChart'), {
  type: 'doughnut', data: {
    labels: D.segment.map(r => r.segment),
    datasets: [{ data: D.segment.map(r => r.revenue), backgroundColor: colors.slice(0, D.segment.length) }]
  }, options: { responsive: true, plugins: { legend: { labels: { color: '#9ca3af' } } } }
});

// Rep table
document.getElementById('repTable').innerHTML = `<table>
<tr><th>Rep</th><th>Region</th><th>Won</th><th>Lost</th><th>Open</th><th>Win Rate</th><th>Revenue</th><th>Avg Cycle</th><th>Stalled</th></tr>
${D.reps.map(r => `<tr><td>${r.owner_name||'—'}</td><td>${r.owner_region}</td><td>${r.deals_won}</td>
<td>${r.deals_lost}</td><td>${r.deals_open}</td><td>${pct(r.win_rate_pct)}</td>
<td>${fmt(r.total_won_revenue)}</td><td>${r.avg_cycle_days_won||'—'}</td><td>${r.stalled_deals}</td></tr>`).join('')}
</table>`;

// Source ROI table
document.getElementById('sourceTable').innerHTML = `<table>
<tr><th>Source</th><th>Deals</th><th>Won</th><th>Win Rate</th><th>Revenue</th><th>Spend</th><th>ROI</th><th>Cost/Won</th></tr>
${D.source_roi.map(r => `<tr><td>${r.lead_source}</td><td>${r.total_deals}</td><td>${r.deals_won}</td>
<td>${pct(r.win_rate_pct)}</td><td>${fmt(r.total_won_revenue)}</td><td>${fmt(r.total_spend||0)}</td>
<td>${r.revenue_to_spend_ratio||'—'}x</td><td>${r.cost_per_won_deal ? fmt(r.cost_per_won_deal) : '—'}</td></tr>`).join('')}
</table>`;

// DQ
document.getElementById('dq').textContent = D.dq_report;
</script>
</body>
</html>
"""


def build_dashboard(db_path: Path = WAREHOUSE_PATH, out_dir: Path = REPORTS_DIR) -> Path:
    data = export_dashboard_data(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    html = DASHBOARD_HTML.replace("__DATA__", json.dumps(data, default=str))
    out = out_dir / "dashboard.html"
    out.write_text(html)

    # Also write data.json for the React dashboard in docs/
    docs_dir = Path(__file__).resolve().parents[2] / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "data.json").write_text(json.dumps(data, default=str))

    return out


if __name__ == "__main__":
    p = build_dashboard()
    print(f"Dashboard written to {p}")
    print(f"React dashboard data written to docs/data.json")
