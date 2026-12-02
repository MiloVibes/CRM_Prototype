-- mart: pipeline snapshot at each month-end
-- Uses the SCD2 stage history to reconstruct what stage each deal was in
-- at any month-end — this is the "time machine" that lets a sales leader
-- answer "what did our pipeline look like on March 1?"

DROP TABLE IF EXISTS fact_pipeline_snapshot;
CREATE TABLE fact_pipeline_snapshot AS
WITH month_ends AS (
    SELECT DISTINCT
        DATE(year_month || '-01', '+1 month', '-1 day') AS snapshot_date
    FROM dim_date
    WHERE date_key BETWEEN '2025-01-01' AND '2026-11-30'
),
deal_stage_at AS (
    SELECT
        m.snapshot_date,
        h.deal_id,
        h.stage
    FROM month_ends m
    JOIN stg_deal_stage_history h
        ON DATETIME(m.snapshot_date || ' 23:59:59') >= h.valid_from
       AND (h.valid_to IS NULL OR DATETIME(m.snapshot_date || ' 23:59:59') < h.valid_to)
    WHERE h.is_current = 1
       OR DATETIME(m.snapshot_date || ' 23:59:59') < h.valid_to
)
SELECT
    ds.snapshot_date,
    ds.deal_id,
    ds.stage,
    d.amount,
    d.segment,
    d.lead_source,
    d.owner_id,
    d.owner_name,
    d.owner_region
FROM deal_stage_at ds
JOIN fact_deals d ON d.deal_id = ds.deal_id
WHERE ds.stage NOT IN ('Closed Won', 'Closed Lost');
