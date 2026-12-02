-- staging: deduplicate stage events, normalize labels, build SCD2 history
-- Step 1: deduplicate on (deal_id, stage, changed_at) keeping first event_id
DROP TABLE IF EXISTS _deduped_events;
CREATE TEMP TABLE _deduped_events AS
WITH normed AS (
    SELECT
        event_id,
        deal_id,
        CASE
            WHEN UPPER(TRIM(stage)) IN ('LEAD', 'NEW LEAD') THEN 'Lead'
            WHEN UPPER(TRIM(stage)) IN ('QUALIFIED', 'SQL') THEN 'Qualified'
            WHEN UPPER(TRIM(stage)) IN ('PROPOSAL', 'PROPOSAL SENT') THEN 'Proposal'
            WHEN UPPER(TRIM(stage)) IN ('NEGOTIATION', 'NEGOTIATING') THEN 'Negotiation'
            WHEN UPPER(TRIM(stage)) IN ('CLOSED WON', 'CLOSED-WON', 'WON') THEN 'Closed Won'
            WHEN UPPER(TRIM(stage)) IN ('CLOSED LOST', 'CLOSED-LOST', 'LOST') THEN 'Closed Lost'
            ELSE TRIM(stage)
        END AS stage,
        DATETIME(changed_at) AS changed_at
    FROM raw_deal_stage_events
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY deal_id, stage, changed_at ORDER BY event_id) AS rn
    FROM normed
)
SELECT event_id, deal_id, stage, changed_at
FROM ranked WHERE rn = 1;

-- Step 2: SCD2 — each row is a period [valid_from, valid_to) for a deal in a stage
DROP TABLE IF EXISTS stg_deal_stage_history;
CREATE TABLE stg_deal_stage_history AS
WITH ordered AS (
    SELECT
        deal_id,
        stage,
        changed_at AS valid_from,
        LEAD(changed_at) OVER (PARTITION BY deal_id ORDER BY changed_at) AS valid_to,
        ROW_NUMBER() OVER (PARTITION BY deal_id ORDER BY changed_at) AS stage_seq
    FROM _deduped_events
)
SELECT
    deal_id,
    stage,
    valid_from,
    valid_to,       -- NULL = current stage
    stage_seq,
    CASE WHEN valid_to IS NULL THEN 1 ELSE 0 END AS is_current,
    -- days in stage (NULL for current open stages; use as-of date)
    ROUND(JULIANDAY(COALESCE(valid_to, DATETIME('now'))) - JULIANDAY(valid_from), 1) AS days_in_stage
FROM ordered;
