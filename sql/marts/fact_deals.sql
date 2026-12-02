-- mart: fact table for deals
DROP TABLE IF EXISTS fact_deals;
CREATE TABLE fact_deals AS
SELECT
    d.deal_id,
    d.account_id,
    d.owner_id,
    u.full_name AS owner_name,
    u.region AS owner_region,
    u.team AS owner_team,
    a.account_name,
    a.industry,
    a.segment,
    d.lead_source,
    d.amount,
    d.current_stage,
    d.created_date,
    d.expected_close_date,
    d.closed_date,

    -- is it won / lost / open?
    CASE
        WHEN d.current_stage = 'Closed Won' THEN 'Won'
        WHEN d.current_stage = 'Closed Lost' THEN 'Lost'
        ELSE 'Open'
    END AS deal_status,

    -- sales cycle (days from creation to close, NULL if open)
    CASE
        WHEN d.closed_at IS NOT NULL AND d._dq_closed_before_created = 0
        THEN ROUND(JULIANDAY(d.closed_at) - JULIANDAY(d.created_at), 1)
    END AS cycle_days,

    -- activity metrics
    act.total_activities,
    act.last_activity_date,
    CASE
        WHEN d.current_stage NOT IN ('Closed Won', 'Closed Lost')
         AND (act.last_activity_date IS NULL
              OR JULIANDAY('2026-11-30') - JULIANDAY(act.last_activity_date) > 30)
        THEN 1 ELSE 0
    END AS is_stalled,

    -- data quality
    d._dq_closed_before_created,
    d._dq_missing_owner,
    d._dq_missing_amount
FROM stg_deals d
LEFT JOIN stg_users u ON u.user_id = d.owner_id
LEFT JOIN stg_accounts a ON a.account_id = d.account_id
LEFT JOIN (
    SELECT
        deal_id,
        COUNT(*) AS total_activities,
        MAX(activity_date) AS last_activity_date
    FROM stg_activities
    GROUP BY deal_id
) act ON act.deal_id = d.deal_id;
