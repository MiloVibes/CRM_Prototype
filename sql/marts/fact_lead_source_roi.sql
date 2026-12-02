-- mart: lead source ROI
DROP TABLE IF EXISTS fact_lead_source_roi;
CREATE TABLE fact_lead_source_roi AS
SELECT
    d.lead_source,
    COUNT(*) AS total_deals,
    SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END) AS deals_won,
    ROUND(100.0 * SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END)
        / NULLIF(COUNT(*), 0), 1) AS win_rate_pct,
    COALESCE(SUM(CASE WHEN deal_status = 'Won' THEN amount END), 0) AS total_won_revenue,
    ROUND(AVG(CASE WHEN deal_status = 'Won' THEN cycle_days END), 1) AS avg_cycle_days,
    ms.total_spend,
    CASE
        WHEN ms.total_spend > 0
        THEN ROUND(SUM(CASE WHEN deal_status = 'Won' THEN amount ELSE 0 END) / ms.total_spend, 2)
    END AS revenue_to_spend_ratio,
    CASE
        WHEN SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END) > 0
        THEN ROUND(ms.total_spend / SUM(CASE WHEN deal_status = 'Won' THEN 1 ELSE 0 END), 2)
    END AS cost_per_won_deal
FROM fact_deals d
LEFT JOIN (
    SELECT lead_source, SUM(spend) AS total_spend
    FROM stg_marketing_spend
    GROUP BY lead_source
) ms ON ms.lead_source = d.lead_source
GROUP BY d.lead_source, ms.total_spend;
