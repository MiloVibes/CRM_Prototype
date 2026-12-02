-- staging: deduplicate accounts and normalize segments
-- Survivorship rule: shortest account_id wins (earliest created), other fields
-- taken from that row.  Fuzzy matching is done by normalizing the name to
-- lowercase-alpha-only and grouping on that key.

DROP TABLE IF EXISTS _acct_norm;
CREATE TEMP TABLE _acct_norm AS
SELECT
    *,
    LOWER(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(
        TRIM(account_name),
        ',',''),'.',''),' ',''),'-',''),'_',''),'''','')) AS norm_name
FROM raw_accounts;

DROP TABLE IF EXISTS stg_accounts;
CREATE TABLE stg_accounts AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY norm_name ORDER BY account_id) AS rn
    FROM _acct_norm
)
SELECT
    account_id,
    TRIM(account_name) AS account_name,
    norm_name,
    COALESCE(NULLIF(TRIM(industry), ''), 'Unknown') AS industry,
    -- normalize segment labels
    CASE
        WHEN UPPER(TRIM(segment)) IN ('SMB', 'S.M.B.', 'SMALL BUSINESS') THEN 'SMB'
        WHEN UPPER(TRIM(segment)) IN ('MID-MARKET', 'MID MARKET', 'MM') THEN 'Mid-Market'
        WHEN UPPER(TRIM(segment)) IN ('ENTERPRISE', 'ENT', 'LARGE') THEN 'Enterprise'
        ELSE TRIM(segment)
    END AS segment,
    owner_id,
    DATE(created_at) AS created_date
FROM ranked
WHERE rn = 1;
