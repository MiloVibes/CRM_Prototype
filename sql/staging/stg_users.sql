-- staging: clean user dimension
DROP TABLE IF EXISTS stg_users;
CREATE TABLE stg_users AS
SELECT
    user_id,
    TRIM(full_name) AS full_name,
    CASE UPPER(TRIM(region))
        WHEN 'EAST' THEN 'East'
        WHEN 'WEST' THEN 'West'
        WHEN 'CENTRAL' THEN 'Central'
        ELSE TRIM(region)
    END AS region,
    TRIM(team) AS team,
    DATE(hired_on) AS hired_date
FROM raw_users;
