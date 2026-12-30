-- ============================================================
-- SnowGuardian · Cost Intelligence Queries
-- All queries run against SNOWFLAKE.ACCOUNT_USAGE (read-only)
-- Uses Cloud Services compute — no warehouse required
-- ============================================================


-- @warehouse_spend
-- Total credits and estimated USD cost per warehouse, last 30 days
-- Ordered by highest spend first
SELECT
    warehouse_name,
    SUM(credits_used)                                   AS total_credits,
    ROUND(SUM(credits_used) * 3.00, 2)                 AS estimated_cost_usd,
    COUNT(*)                                            AS session_count,
    MIN(start_time)::DATE                               AS first_seen,
    MAX(start_time)::DATE                               AS last_seen
FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
WHERE start_time >= DATEADD(DAY, -30, CURRENT_TIMESTAMP)
GROUP BY warehouse_name
ORDER BY total_credits DESC;


-- @idle_warehouses
-- Identifies warehouses that ran but executed no queries (pure idle burn)
-- idle_pct = percentage of hourly slots where credits_used = 0
WITH activity AS (
    SELECT
        warehouse_name,
        SUM(CASE WHEN credits_used > 0 THEN 1 ELSE 0 END)  AS active_hours,
        COUNT(*)                                             AS total_hours,
        SUM(credits_used)                                    AS total_credits_used
    FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
    WHERE start_time >= DATEADD(DAY, -30, CURRENT_TIMESTAMP)
    GROUP BY warehouse_name
)
SELECT
    warehouse_name,
    active_hours,
    total_hours,
    ROUND((1 - active_hours::FLOAT / NULLIF(total_hours, 0)) * 100, 1)  AS idle_pct,
    ROUND(total_credits_used * 3.00, 2)                                  AS total_cost_usd,
    ROUND(
        (1 - active_hours::FLOAT / NULLIF(total_hours, 0))
        * total_credits_used * 3.00, 2
    )                                                                    AS wasted_cost_usd
FROM activity
WHERE total_hours > 0
ORDER BY idle_pct DESC;


-- @long_queries
-- Queries that ran longer than 5 minutes in the last 30 days
-- These are the top candidates for query optimization
SELECT
    query_id,
    user_name,
    warehouse_name,
    warehouse_size,
    query_type,
    -- Truncate query text to 200 chars for display
    LEFT(query_text, 200)                               AS query_preview,
    ROUND(total_elapsed_time / 1000.0 / 60, 1)         AS duration_minutes,
    ROUND(bytes_scanned / 1024 / 1024 / 1024.0, 2)     AS gb_scanned,
    ROUND(credits_used_cloud_services, 6)               AS credits_used,
    partitions_scanned,
    partitions_total,
    ROUND(
        partitions_scanned::FLOAT
        / NULLIF(partitions_total, 0) * 100, 1
    )                                                   AS partition_scan_pct,
    start_time,
    end_time
FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
WHERE start_time        >= DATEADD(DAY, -30, CURRENT_TIMESTAMP)
  AND total_elapsed_time > 300000          -- 5 minutes in milliseconds
  AND execution_status   = 'SUCCESS'
  AND query_type        != 'SHOW'          -- exclude metadata queries
ORDER BY total_elapsed_time DESC
LIMIT 50;


-- @cost_spikes
-- Days where spend exceeded 150% of the rolling 7-day baseline
-- Each row = a day that needs investigation
WITH daily_spend AS (
    SELECT
        DATE(start_time)                            AS spend_date,
        SUM(credits_used)                           AS daily_credits,
        ROUND(SUM(credits_used) * 3.00, 2)         AS daily_cost_usd
    FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
    WHERE start_time >= DATEADD(DAY, -30, CURRENT_TIMESTAMP)
    GROUP BY DATE(start_time)
),
with_baseline AS (
    SELECT
        spend_date,
        daily_credits,
        daily_cost_usd,
        ROUND(
            AVG(daily_credits) OVER (
                ORDER BY spend_date
                ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING
            ), 4
        )                                           AS rolling_7d_avg_credits
    FROM daily_spend
)
SELECT
    spend_date,
    daily_credits,
    daily_cost_usd,
    ROUND(rolling_7d_avg_credits, 4)               AS baseline_credits,
    ROUND(rolling_7d_avg_credits * 3.00, 2)        AS baseline_cost_usd,
    ROUND(
        (daily_credits - rolling_7d_avg_credits)
        / NULLIF(rolling_7d_avg_credits, 0) * 100, 1
    )                                               AS pct_above_baseline,
    ROUND(
        (daily_credits - rolling_7d_avg_credits) * 3.00, 2
    )                                               AS excess_cost_usd
FROM with_baseline
WHERE daily_credits > rolling_7d_avg_credits * 1.5   -- 50% above baseline = spike
  AND rolling_7d_avg_credits IS NOT NULL              -- need at least 1 prior day
ORDER BY spend_date DESC;


-- @daily_spend_trend
-- Full 30-day daily spend trend (used for the trend line chart)
-- No spike filtering — all days included
SELECT
    DATE(start_time)                            AS spend_date,
    SUM(credits_used)                           AS daily_credits,
    ROUND(SUM(credits_used) * 3.00, 2)         AS daily_cost_usd,
    COUNT(DISTINCT warehouse_name)              AS warehouses_active
FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
WHERE start_time >= DATEADD(DAY, -30, CURRENT_TIMESTAMP)
GROUP BY DATE(start_time)
ORDER BY spend_date ASC;
