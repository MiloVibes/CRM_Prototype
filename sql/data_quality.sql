-- data quality checks — each query returns (check_name, status, detail)
-- Pipeline fails if any FAIL row is returned.

SELECT 'unique_deal_ids' AS check_name,
       CASE WHEN cnt = uniq THEN 'PASS' ELSE 'FAIL' END AS status,
       cnt || ' total, ' || uniq || ' unique' AS detail
FROM (SELECT COUNT(*) cnt, COUNT(DISTINCT deal_id) uniq FROM stg_deals);

SELECT 'unique_account_ids',
       CASE WHEN cnt = uniq THEN 'PASS' ELSE 'FAIL' END,
       cnt || ' total, ' || uniq || ' unique'
FROM (SELECT COUNT(*) cnt, COUNT(DISTINCT account_id) uniq FROM stg_accounts);

SELECT 'deals_closed_before_created',
       CASE WHEN n = 0 THEN 'PASS' ELSE 'WARN' END,
       n || ' deals have closed_at < created_at (flagged, not removed)'
FROM (SELECT SUM(_dq_closed_before_created) n FROM stg_deals);

SELECT 'deals_missing_owner',
       CASE WHEN n = 0 THEN 'PASS' ELSE 'WARN' END,
       n || ' deals have no owner'
FROM (SELECT SUM(_dq_missing_owner) n FROM stg_deals);

SELECT 'deals_missing_amount',
       CASE WHEN n = 0 THEN 'PASS' ELSE 'WARN' END,
       n || ' deals have no amount'
FROM (SELECT SUM(_dq_missing_amount) n FROM stg_deals);

SELECT 'valid_stage_labels',
       CASE WHEN bad = 0 THEN 'PASS' ELSE 'FAIL' END,
       bad || ' deals with unrecognized stage'
FROM (SELECT COUNT(*) bad FROM stg_deals
      WHERE current_stage NOT IN ('Lead','Qualified','Proposal','Negotiation','Closed Won','Closed Lost'));

SELECT 'stage_history_no_orphans',
       CASE WHEN orphans = 0 THEN 'PASS' ELSE 'FAIL' END,
       orphans || ' stage-history rows reference a missing deal'
FROM (SELECT COUNT(*) orphans FROM stg_deal_stage_history h
      WHERE NOT EXISTS (SELECT 1 FROM stg_deals d WHERE d.deal_id = h.deal_id));

SELECT 'fact_deals_row_count',
       CASE WHEN n > 0 THEN 'PASS' ELSE 'FAIL' END,
       n || ' rows in fact_deals'
FROM (SELECT COUNT(*) n FROM fact_deals);

SELECT 'pipeline_snapshot_populated',
       CASE WHEN n > 0 THEN 'PASS' ELSE 'FAIL' END,
       n || ' rows in fact_pipeline_snapshot'
FROM (SELECT COUNT(*) n FROM fact_pipeline_snapshot);

SELECT 'conversion_rates_populated',
       CASE WHEN n = 5 THEN 'PASS' ELSE 'WARN' END,
       n || ' stages in fact_stage_conversions (expected 5)'
FROM (SELECT COUNT(*) n FROM fact_stage_conversions);
