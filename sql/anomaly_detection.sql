-- ============================================================
-- Anomaly Detection Queries
-- Each returns: (category, title, detail, affected_entity,
--                metric_value, baseline_value, severity)
-- Severity: CRITICAL / WARNING / INFO
-- ============================================================

-- 1. Stale pipeline — deals stuck in the same stage >90 days
SELECT
    'stale_pipeline' AS category,
    'Deal stuck in ' || h.stage || ' for ' || CAST(ROUND(h.days_in_stage) AS INTEGER) || ' days' AS title,
    d.owner_name || '''s deal "' || d.deal_id || '" ($' ||
        PRINTF('%,.0f', d.amount) || ') has not moved since ' ||
        DATE(h.valid_from) AS detail,
    d.deal_id AS affected_entity,
    ROUND(h.days_in_stage) AS metric_value,
    90 AS baseline_value,
    CASE
        WHEN h.days_in_stage > 180 THEN 'CRITICAL'
        ELSE 'WARNING'
    END AS severity
FROM stg_deal_stage_history h
JOIN fact_deals d ON d.deal_id = h.deal_id
WHERE h.is_current = 1
  AND h.stage NOT IN ('Closed Won', 'Closed Lost')
  AND h.days_in_stage > 90
ORDER BY h.days_in_stage DESC
LIMIT 20;

-- 2. Revenue concentration — single deals >15% of open pipeline
SELECT
    'revenue_concentration' AS category,
    'Deal represents ' || ROUND(100.0 * d.amount / pipe.total, 1) || '% of open pipeline' AS title,
    'Deal "' || d.deal_id || '" by ' || COALESCE(d.owner_name, 'Unknown') ||
        ' ($' || PRINTF('%,.0f', d.amount) || ') is ' ||
        ROUND(100.0 * d.amount / pipe.total, 1) ||
        '% of total $' || PRINTF('%,.0f', pipe.total) || ' pipeline' AS detail,
    d.deal_id AS affected_entity,
    ROUND(100.0 * d.amount / pipe.total, 1) AS metric_value,
    15.0 AS baseline_value,
    CASE
        WHEN 100.0 * d.amount / pipe.total > 30 THEN 'CRITICAL'
        ELSE 'WARNING'
    END AS severity
FROM fact_deals d
CROSS JOIN (
    SELECT SUM(amount) AS total FROM fact_deals WHERE deal_status = 'Open'
) pipe
WHERE d.deal_status = 'Open'
  AND pipe.total > 0
  AND 100.0 * d.amount / pipe.total > 15
ORDER BY d.amount DESC;

-- 3. Rep performance outlier — win rate >50% below team average
SELECT
    'rep_performance_shift' AS category,
    r.owner_name || ': win rate ' || r.win_rate_pct || '% vs team avg ' || ROUND(team.avg_wr, 1) || '%' AS title,
    r.owner_name || ' (' || r.owner_region || ') has closed ' ||
        r.deals_won || ' of ' || (r.deals_won + r.deals_lost) || ' decided deals (' ||
        r.win_rate_pct || '%) — team average is ' || ROUND(team.avg_wr, 1) || '%' AS detail,
    r.owner_name AS affected_entity,
    r.win_rate_pct AS metric_value,
    ROUND(team.avg_wr, 1) AS baseline_value,
    CASE
        WHEN r.win_rate_pct < team.avg_wr * 0.3 THEN 'CRITICAL'
        ELSE 'WARNING'
    END AS severity
FROM fact_rep_performance r
CROSS JOIN (
    SELECT AVG(win_rate_pct) AS avg_wr
    FROM fact_rep_performance
    WHERE win_rate_pct IS NOT NULL
) team
WHERE r.win_rate_pct IS NOT NULL
  AND r.win_rate_pct < team.avg_wr * 0.5
  AND (r.deals_won + r.deals_lost) >= 5;

-- 4. Source cost spike — cost per won deal >2x overall average
SELECT
    'source_cost_spike' AS category,
    lead_source || ': cost/won $' || PRINTF('%,.0f', cost_per_won_deal) ||
        ' vs avg $' || PRINTF('%,.0f', overall.avg_cpw) AS title,
    'Lead source "' || lead_source || '" costs $' ||
        PRINTF('%,.0f', cost_per_won_deal) || ' per won deal — ' ||
        ROUND(cost_per_won_deal / overall.avg_cpw, 1) ||
        'x the overall average of $' || PRINTF('%,.0f', overall.avg_cpw) AS detail,
    lead_source AS affected_entity,
    ROUND(cost_per_won_deal) AS metric_value,
    ROUND(overall.avg_cpw) AS baseline_value,
    CASE
        WHEN cost_per_won_deal > overall.avg_cpw * 3 THEN 'CRITICAL'
        ELSE 'WARNING'
    END AS severity
FROM fact_lead_source_roi r
CROSS JOIN (
    SELECT AVG(cost_per_won_deal) AS avg_cpw
    FROM fact_lead_source_roi
    WHERE cost_per_won_deal IS NOT NULL AND cost_per_won_deal > 0
) overall
WHERE r.cost_per_won_deal IS NOT NULL
  AND r.cost_per_won_deal > 0
  AND overall.avg_cpw > 0
  AND r.cost_per_won_deal > overall.avg_cpw * 2;

-- 5. Conversion rate drop — stages where conversion dropped >30% vs funnel average
SELECT
    'conversion_drop' AS category,
    stage || ' conversion ' || conversion_rate_pct || '% — ' ||
        ROUND(100 - 100.0 * conversion_rate_pct / avg_conv.avg_cr, 0) ||
        '% below average' AS title,
    'Stage "' || stage || '" converts at ' || conversion_rate_pct ||
        '% while the average across stages is ' ||
        ROUND(avg_conv.avg_cr, 1) || '%' AS detail,
    stage AS affected_entity,
    conversion_rate_pct AS metric_value,
    ROUND(avg_conv.avg_cr, 1) AS baseline_value,
    'WARNING' AS severity
FROM fact_stage_conversions
CROSS JOIN (
    SELECT AVG(conversion_rate_pct) AS avg_cr
    FROM fact_stage_conversions
    WHERE conversion_rate_pct IS NOT NULL
) avg_conv
WHERE conversion_rate_pct IS NOT NULL
  AND avg_conv.avg_cr > 0
  AND conversion_rate_pct < avg_conv.avg_cr * 0.7;

-- 6. Suspicious round-number clustering — deals with round amounts on same rep
SELECT
    'suspicious_amounts' AS category,
    owner_name || ': ' || round_count || ' round-number deals ($' ||
        PRINTF('%,.0f', round_total) || ')' AS title,
    owner_name || ' has ' || round_count ||
        ' deals with perfectly round amounts (multiples of $10K) totaling $' ||
        PRINTF('%,.0f', round_total) ||
        '. This may indicate estimated rather than negotiated pricing.' AS detail,
    owner_name AS affected_entity,
    round_count AS metric_value,
    3 AS baseline_value,
    CASE WHEN round_count > 8 THEN 'WARNING' ELSE 'INFO' END AS severity
FROM (
    SELECT
        owner_name,
        COUNT(*) AS round_count,
        SUM(amount) AS round_total
    FROM fact_deals
    WHERE amount IS NOT NULL
      AND CAST(amount AS INTEGER) % 10000 = 0
      AND amount >= 10000
      AND owner_name IS NOT NULL
    GROUP BY owner_name
    HAVING COUNT(*) > 3
)
ORDER BY round_count DESC;
