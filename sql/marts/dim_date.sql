-- mart: date dimension covering the data range
DROP TABLE IF EXISTS dim_date;
CREATE TABLE dim_date AS
WITH RECURSIVE dates(d) AS (
    VALUES('2024-06-01')
    UNION ALL
    SELECT DATE(d, '+1 day') FROM dates WHERE d < '2026-12-31'
)
SELECT
    d AS date_key,
    CAST(STRFTIME('%Y', d) AS INTEGER) AS year,
    CAST(STRFTIME('%m', d) AS INTEGER) AS month,
    CAST(STRFTIME('%d', d) AS INTEGER) AS day_of_month,
    CASE CAST(STRFTIME('%w', d) AS INTEGER)
        WHEN 0 THEN 'Sun' WHEN 1 THEN 'Mon' WHEN 2 THEN 'Tue'
        WHEN 3 THEN 'Wed' WHEN 4 THEN 'Thu' WHEN 5 THEN 'Fri'
        ELSE 'Sat'
    END AS day_of_week,
    STRFTIME('%Y', d) || '-Q' || ((CAST(STRFTIME('%m',d) AS INT)-1)/3 + 1) AS quarter,
    STRFTIME('%Y-%m', d) AS year_month,
    CASE WHEN CAST(STRFTIME('%w', d) AS INT) IN (0, 6) THEN 0 ELSE 1 END AS is_weekday
FROM dates;
