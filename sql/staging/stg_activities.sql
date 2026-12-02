-- staging: clean activities
DROP TABLE IF EXISTS stg_activities;
CREATE TABLE stg_activities AS
SELECT
    activity_id,
    deal_id,
    contact_id,
    owner_id,
    LOWER(TRIM(activity_type)) AS activity_type,
    DATETIME(occurred_at) AS occurred_at,
    DATE(occurred_at) AS activity_date
FROM raw_activities;
