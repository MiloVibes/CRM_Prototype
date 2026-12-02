-- mart: per-rep performance summary
DROP TABLE IF EXISTS fact_rep_performance;
CREATE TABLE fact_rep_performance AS
SELECT
    d.owner_id,
    d.owner_name,
    d.owner_region,
    d.owner_team,
    COUNT(*) AS total_deals,
    SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END) AS deals_won,
    SUM(CASE WHEN deal_status = 'Lost' THEN 1 ELSE 0 END) AS deals_lost,
    SUM(CASE WHEN deal_status = 'Open' THEN 1 ELSE 0 END) AS deals_open,
    ROUND(100.0 * SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN deal_status IN ('Won','Lost') THEN 1 END), 0), 1) AS win_rate_pct,
    COALESCE(SUM(CASE WHEN deal_status = 'Won' THEN amount END), 0) AS total_won_revenue,
    ROUND(AVG(CASE WHEN deal_status = 'Won' THEN cycle_days END), 1) AS avg_cycle_days_won,
    ROUND(AVG(total_activities), 1) AS avg_activities_per_deal,
    SUM(is_stalled) AS stalled_deals,
    COALESCE(SUM(CASE WHEN deal_status = 'Open' THEN amount END), 0) AS open_pipeline_value
FROM fact_deals d
WHERE d.owner_id IS NOT NULL
GROUP BY d.owner_id, d.owner_name, d.owner_region, d.owner_team;
