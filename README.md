# CRM Revenue Intelligence Pipeline

An end-to-end data engineering project that builds the analytics backbone behind a CRM. It generates realistic (messy) sales data, ingests it idempotently into a SQLite warehouse, transforms it through staging and mart layers, runs data quality checks, and serves an interactive dashboard.

Built to demonstrate data engineering, warehouse modeling, and BI skills on a realistic CRM domain.

## Architecture

```
┌─────────────────┐     ┌──────────────┐     ┌──────────────────────────┐
│  Data Generator  │────▸│   Raw CSVs   │────▸│  SQLite Warehouse (raw_) │
│  (Faker/NumPy)   │     │  batch_001/  │     │                          │
│                  │     │  batch_002/  │     │  Idempotent upserts      │
└─────────────────┘     └──────────────┘     │  Content-hash skip       │
                                              └────────────┬─────────────┘
                                                           │
                                              ┌────────────▼─────────────┐
                                              │   Staging (stg_)         │
                                              │                          │
                                              │  • Fuzzy deduplication   │
                                              │  • Label normalization   │
                                              │  • Date parsing          │
                                              │  • SCD2 stage history    │
                                              │  • DQ flags              │
                                              └────────────┬─────────────┘
                                                           │
                                              ┌────────────▼─────────────┐
                                              │   Marts (fact_ / dim_)   │
                                              │                          │
                                              │  • fact_deals            │
                                              │  • fact_pipeline_snapshot │
                                              │  • fact_stage_conversions │
                                              │  • fact_rep_performance  │
                                              │  • fact_lead_source_roi  │
                                              │  • dim_accounts          │
                                              │  • dim_date              │
                                              └────────────┬─────────────┘
                                                           │
                                              ┌────────────▼─────────────┐
                                              │   Dashboard (Chart.js)   │
                                              │   + Data Quality Report  │
                                              └──────────────────────────┘
```

## Quick Start

```bash
# No external dependencies — uses only Python 3.10+ stdlib + pandas + numpy
git clone https://github.com/MiloVibes/CRM_Prototype.git
cd CRM_Prototype

# Run the full pipeline: generate → ingest → transform → dashboard
make run

# Open the dashboard
open reports/dashboard.html   # macOS
# or: xdg-open reports/dashboard.html   # Linux

# Run tests
make test
```

## What This Demonstrates

### Data Engineering

| Skill | Where |
|---|---|
| **Synthetic data with realistic mess** | `generate.py` — duplicates, inconsistent labels, mixed date formats, null fields, impossible dates |
| **Idempotent incremental ingestion** | `ingest.py` — upserts on natural keys, content-hash skip, late-arrival guards |
| **Layered warehouse modeling** | `sql/staging/` → `sql/marts/` — raw, staging (cleaned), marts (business-ready) |
| **SCD2 slowly-changing dimensions** | `stg_deal_stage_events.sql` — reconstructs pipeline state at any point in time |
| **Fuzzy deduplication** | `stg_accounts.sql` — normalize-and-group survivorship rule |
| **Data quality framework** | `data_quality.sql` — 10 automated checks with PASS/WARN/FAIL |
| **Column-level lineage** | `lineage.py` — parses all SQL to build a DAG of column dependencies across layers |
| **Anomaly detection** | `anomaly_detection.sql` + `anomalies.py` — 6 statistical/business-rule anomaly checks |
| **Star schema design** | `fact_deals`, `dim_accounts`, `dim_date` — optimized for BI queries |

### Business Intelligence

| Metric | Definition |
|---|---|
| **Win Rate** | `deals_won / (deals_won + deals_lost)` — excludes open deals |
| **Pipeline Velocity** | Pipeline value × win rate / avg cycle days |
| **Sales Cycle** | Days from deal creation to close (won deals only, excludes DQ-flagged) |
| **Stage Conversion** | Deals reaching stage N / deals reaching stage N-1 |
| **Lead Source ROI** | Won revenue / marketing spend per source |
| **Cost per Won Deal** | Total source spend / deals won from that source |
| **Stalled Deals** | Open deals with no activity in 30+ days |
| **Pipeline Snapshot** | SCD2-reconstructed pipeline value at each month-end |
| **Anomaly: Stale Pipeline** | Deals stuck in the same stage for >90 days |
| **Anomaly: Revenue Concentration** | Single deals representing >15% of total pipeline |
| **Anomaly: Rep Performance Shift** | Reps with win rate >50% below team average |
| **Anomaly: Source Cost Spike** | Lead sources with cost-per-won-deal >2x overall average |
| **Anomaly: Conversion Drop** | Stage conversion rates >30% below funnel average |
| **Anomaly: Suspicious Amounts** | Reps with clusters of round-number deal amounts |

## Project Structure

```
CRM_Prototype/
├── src/crm_pipeline/
│   ├── __init__.py          # config, constants
│   ├── generate.py          # synthetic data generator
│   ├── ingest.py            # idempotent CSV → warehouse loader
│   ├── transform.py         # SQL execution engine + DQ runner
│   ├── lineage.py           # column-level lineage parser (SQL → DAG)
│   ├── anomalies.py         # anomaly detection runner
│   ├── pipeline.py          # end-to-end orchestrator
│   └── dashboard.py         # HTML dashboard + data export
├── sql/
│   ├── staging/             # 7 staging transforms
│   ├── marts/               # 7 mart tables (facts + dimensions)
│   ├── data_quality.sql     # 10 automated checks
│   └── anomaly_detection.sql # 6 anomaly detection queries
├── tests/
│   └── test_pipeline.py     # 12 integration + unit tests
├── Makefile
└── README.md
```

## Data Model

### Source Tables (raw_)
- **users** — 14 sales reps across 3 regions
- **accounts** — ~420 unique companies (with ~50 deliberate duplicates)
- **contacts** — ~700 contacts with email deduplication targets
- **deals** — 1,500 deals across the full sales funnel
- **deal_stage_events** — stage transition history (with duplicates)
- **activities** — calls, emails, meetings, demos
- **marketing_spend** — monthly spend by lead source

### Mart Tables
- **fact_deals** — one row per deal with current state, cycle time, activity counts, stalled flag, DQ flags
- **fact_pipeline_snapshot** — month-end pipeline reconstruction via SCD2
- **fact_stage_conversions** — funnel conversion rates
- **fact_rep_performance** — per-rep win rate, revenue, cycle time, stalled count
- **fact_lead_source_roi** — source performance against marketing spend
- **dim_accounts** — enriched account dimension with contact/deal counts
- **dim_date** — calendar dimension

## Design Decisions

**SQLite over Postgres/DuckDB:** Zero-dependency setup. The SQL is standard and ports directly to any warehouse (Snowflake, BigQuery, Redshift) — the patterns matter more than the engine.

**Two-batch ingestion:** Simulates a real incremental data pipeline where batches overlap, rows are re-delivered, and late-arriving updates must not clobber newer state.

**SCD2 for stage history:** Enables "time travel" queries — what did the pipeline look like on March 1? Most CRM projects track only current state; this tracks the full history.

**DQ flags over DQ filters:** Bad data is flagged, not removed. The dashboard and reports show the flags. This is how production pipelines work — you don't silently drop rows.

**Self-contained HTML dashboard:** No server required. Opens in any browser, works offline. Uses Chart.js from CDN for interactive charts.

**Column-level lineage via SQL parsing:** Rather than relying on external tools like sqlglot, the lineage parser uses regex-based extraction tuned to this project's SQL patterns. It maps every column from raw CSVs through staging to mart tables, producing a navigable DAG.

**Statistical anomaly detection in SQL:** Anomaly queries compare each metric against its own baseline (team averages, historical rates, pipeline totals) rather than using fixed thresholds. This catches context-dependent outliers — a 10% win rate is fine for cold outbound but alarming for referrals.

## Tests

```
test_generate_produces_all_tables    — all 7 source tables are created
test_generate_has_dirty_data         — messy labels, null owners, impossible dates exist
test_ingest_idempotent               — re-ingesting same files produces 0 new rows
test_full_pipeline_dq                — no FAIL checks after full run
test_staging_deduplicates_accounts   — staging has fewer accounts than raw
test_stage_history_scd2              — every deal has exactly 1 current stage
test_conversion_funnel_monotonic     — funnel counts decrease stage over stage
test_lineage_parses_all_layers       — raw/staging/mart tables parsed with edges
test_lineage_edges_reference_valid   — every edge points to valid source/target nodes
test_anomaly_detection_runs          — anomaly queries execute and find alerts
test_anomaly_severity_classification — all alerts have valid severity + required fields
test_anomaly_summary_counts          — severity counts match total
```

## Extending This

- **Swap SQLite for DuckDB/Postgres** — the SQL is portable
- **Add dbt** — the `sql/` files map 1:1 to dbt models
- **Add Dagster/Airflow** — `pipeline.py` is already structured as generate → ingest → transform
- **Connect to a real CRM API** — replace `generate.py` with a Salesforce/HubSpot extractor
- **Add forecasting** — use the SCD2 snapshots to build a weighted pipeline forecast
