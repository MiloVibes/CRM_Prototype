-- staging: normalize stages, parse dates, flag anomalies
DROP TABLE IF EXISTS stg_deals;
CREATE TABLE stg_deals AS
SELECT
    deal_id,
    account_id,
    owner_id,
    COALESCE(NULLIF(TRIM(lead_source), ''), 'Unknown') AS lead_source,
    CAST(amount AS REAL) AS amount,

    -- normalize stage labels
    CASE
        WHEN UPPER(TRIM(stage)) IN ('LEAD', 'NEW LEAD') THEN 'Lead'
        WHEN UPPER(TRIM(stage)) IN ('QUALIFIED', 'SQL') THEN 'Qualified'
        WHEN UPPER(TRIM(stage)) IN ('PROPOSAL', 'PROPOSAL SENT') THEN 'Proposal'
        WHEN UPPER(TRIM(stage)) IN ('NEGOTIATION', 'NEGOTIATING') THEN 'Negotiation'
        WHEN UPPER(TRIM(stage)) IN ('CLOSED WON', 'CLOSED-WON', 'WON') THEN 'Closed Won'
        WHEN UPPER(TRIM(stage)) IN ('CLOSED LOST', 'CLOSED-LOST', 'LOST') THEN 'Closed Lost'
        ELSE TRIM(stage)
    END AS current_stage,

    -- handle mixed date formats: ISO and m/d/Y
    CASE
        WHEN created_at LIKE '%/%' THEN
            SUBSTR(created_at, -4, 4) || '-' ||
            PRINTF('%02d', CAST(SUBSTR(created_at, 1, INSTR(created_at,'/')-1) AS INTEGER)) || '-' ||
            PRINTF('%02d', CAST(SUBSTR(created_at, INSTR(created_at,'/')+1,
                INSTR(SUBSTR(created_at, INSTR(created_at,'/')+1),'/')-1) AS INTEGER))
        ELSE DATE(created_at)
    END AS created_date,

    DATETIME(created_at) AS created_at,
    DATE(expected_close_date) AS expected_close_date,
    DATETIME(closed_at) AS closed_at,
    DATE(closed_at) AS closed_date,
    DATETIME(updated_at) AS updated_at,

    -- data quality flags
    CASE WHEN closed_at IS NOT NULL AND closed_at < created_at THEN 1 ELSE 0 END AS _dq_closed_before_created,
    CASE WHEN owner_id IS NULL THEN 1 ELSE 0 END AS _dq_missing_owner,
    CASE WHEN amount IS NULL THEN 1 ELSE 0 END AS _dq_missing_amount
FROM raw_deals;
