-- mart: stage-to-stage conversion rates
DROP TABLE IF EXISTS fact_stage_conversions;
CREATE TABLE fact_stage_conversions AS
WITH stage_order AS (
    SELECT 'Lead' AS stage, 1 AS ord UNION ALL
    SELECT 'Qualified', 2 UNION ALL
    SELECT 'Proposal', 3 UNION ALL
    SELECT 'Negotiation', 4 UNION ALL
    SELECT 'Closed Won', 5
),
reached AS (
    -- every stage a deal reached (from the SCD2 history)
    SELECT DISTINCT deal_id, stage
    FROM stg_deal_stage_history
),
funnel AS (
    SELECT
        so.stage,
        so.ord,
        COUNT(DISTINCT r.deal_id) AS deals_reached
    FROM stage_order so
    LEFT JOIN reached r ON r.stage = so.stage
    GROUP BY so.stage, so.ord
)
SELECT
    f.stage,
    f.deals_reached,
    LAG(f.deals_reached) OVER (ORDER BY f.ord) AS prev_stage_deals,
    CASE
        WHEN LAG(f.deals_reached) OVER (ORDER BY f.ord) > 0
        THEN ROUND(100.0 * f.deals_reached / LAG(f.deals_reached) OVER (ORDER BY f.ord), 1)
    END AS conversion_rate_pct
FROM funnel f
ORDER BY f.ord;
