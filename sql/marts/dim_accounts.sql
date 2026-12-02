-- mart: account dimension
DROP TABLE IF EXISTS dim_accounts;
CREATE TABLE dim_accounts AS
SELECT
    a.account_id,
    a.account_name,
    a.industry,
    a.segment,
    a.owner_id,
    u.full_name AS owner_name,
    u.region AS owner_region,
    a.created_date,
    COUNT(DISTINCT c.contact_id) AS contact_count,
    COUNT(DISTINCT d.deal_id) AS deal_count,
    COALESCE(SUM(CASE WHEN d.current_stage = 'Closed Won' THEN d.amount END), 0) AS total_won_revenue
FROM stg_accounts a
LEFT JOIN stg_users u ON u.user_id = a.owner_id
LEFT JOIN stg_contacts c ON c.account_id = a.account_id
LEFT JOIN stg_deals d ON d.account_id = a.account_id
GROUP BY a.account_id, a.account_name, a.industry, a.segment,
         a.owner_id, u.full_name, u.region, a.created_date;
