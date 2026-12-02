-- staging: deduplicate contacts on normalized email
DROP TABLE IF EXISTS stg_contacts;
CREATE TABLE stg_contacts AS
WITH normed AS (
    SELECT
        *,
        LOWER(TRIM(email)) AS norm_email
    FROM raw_contacts
    WHERE email IS NOT NULL AND TRIM(email) <> ''
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY norm_email ORDER BY contact_id) AS rn
    FROM normed
)
SELECT
    contact_id,
    -- map to the surviving deduplicated account
    COALESCE(sa.account_id, r.account_id) AS account_id,
    TRIM(r.first_name) AS first_name,
    TRIM(r.last_name) AS last_name,
    r.norm_email AS email,
    TRIM(r.title) AS title,
    DATE(r.created_at) AS created_date
FROM ranked r
LEFT JOIN stg_accounts sa
    ON sa.account_id = r.account_id
WHERE r.rn = 1

UNION ALL

-- contacts with no email: keep them but flag
SELECT
    contact_id,
    COALESCE(sa.account_id, rc.account_id) AS account_id,
    TRIM(first_name) AS first_name,
    TRIM(last_name) AS last_name,
    NULL AS email,
    TRIM(title) AS title,
    DATE(created_at) AS created_date
FROM raw_contacts rc
LEFT JOIN stg_accounts sa ON sa.account_id = rc.account_id
WHERE email IS NULL OR TRIM(email) = '';
