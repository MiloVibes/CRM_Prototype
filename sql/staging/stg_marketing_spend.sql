-- staging: marketing spend (already clean, light transform)
DROP TABLE IF EXISTS stg_marketing_spend;
CREATE TABLE stg_marketing_spend AS
SELECT
    month,
    TRIM(lead_source) AS lead_source,
    CAST(spend AS REAL) AS spend
FROM raw_marketing_spend;
