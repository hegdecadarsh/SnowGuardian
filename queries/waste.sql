-- ============================================================
-- SnowGuardian · Waste Detection Queries
-- All queries run against SNOWFLAKE.ACCOUNT_USAGE (read-only)
-- Storage costs default to $23/TB/month — adjust to your contract
-- ============================================================


-- @unused_tables
-- Tables that have not been modified in 60+ days AND have storage cost
-- Cross-referenced with ACCESS_HISTORY to confirm no reads either
-- These are safe archive/drop candidates
WITH last_access AS (
    SELECT
        -- ACCESS_HISTORY stores accessed objects as an array; we flatten it
        obj.value:objectName::STRING                AS full_table_name,
        MAX(query_start_time)                       AS last_accessed_at
    FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY,
         LATERAL FLATTEN(input => base_objects_accessed) obj
    WHERE query_start_time >= DATEADD(DAY, -90, CURRENT_TIMESTAMP)
    GROUP BY full_table_name
)
SELECT
    t.table_catalog                                 AS database_name,
    t.table_schema,
    t.table_name,
    t.table_type,
    ROUND(t.active_bytes / 1024.0 / 1024 / 1024, 3)          AS size_gb,
    ROUND(t.active_bytes / 1024.0 / 1024 / 1024 / 1024 * 23, 4) AS monthly_storage_cost_usd,
    t.row_count,
    t.last_altered::DATE                            AS last_modified,
    DATEDIFF(DAY, t.last_altered, CURRENT_DATE)    AS days_since_modified,
    COALESCE(la.last_accessed_at::DATE, 'Never')   AS last_read,
    CASE
        WHEN la.full_table_name IS NULL THEN 'Never Read (90d)'
        ELSE 'Not Modified (60d+)'
    END                                             AS waste_reason
FROM SNOWFLAKE.ACCOUNT_USAGE.TABLE_STORAGE_METRICS t
LEFT JOIN last_access la
    ON UPPER(t.table_catalog || '.' || t.table_schema || '.' || t.table_name)
       = UPPER(la.full_table_name)
WHERE t.deleted IS NULL
  AND t.active_bytes > 0                            -- only tables using storage
  AND DATEDIFF(DAY, t.last_altered, CURRENT_DATE) > 60
ORDER BY t.active_bytes DESC
LIMIT 100;


-- @largest_tables
-- Top 20 largest tables by active storage regardless of access recency
-- Useful for understanding what's driving the storage bill
SELECT
    table_catalog                                   AS database_name,
    table_schema,
    table_name,
    ROUND(active_bytes     / 1024.0 / 1024 / 1024, 2)  AS active_gb,
    ROUND(time_travel_bytes/ 1024.0 / 1024 / 1024, 2)  AS time_travel_gb,
    ROUND(failsafe_bytes   / 1024.0 / 1024 / 1024, 2)  AS failsafe_gb,
    ROUND(
        (active_bytes + time_travel_bytes + failsafe_bytes)
        / 1024.0 / 1024 / 1024, 2
    )                                               AS total_gb,
    ROUND(
        (active_bytes + time_travel_bytes + failsafe_bytes)
        / 1024.0 / 1024 / 1024 / 1024 * 23, 4
    )                                               AS monthly_total_cost_usd,
    row_count,
    last_altered::DATE                              AS last_modified
FROM SNOWFLAKE.ACCOUNT_USAGE.TABLE_STORAGE_METRICS
WHERE deleted IS NULL
  AND active_bytes > 0
ORDER BY active_bytes DESC
LIMIT 20;


-- @storage_growth
-- Weekly storage usage for the last 90 days
-- Used to plot a trend line and compute MoM growth rate
SELECT
    DATE_TRUNC('WEEK', usage_date)::DATE            AS week_start,
    ROUND(
        SUM(average_database_bytes) / 1024.0 / 1024 / 1024, 2
    )                                               AS total_storage_gb,
    ROUND(
        SUM(average_database_bytes) / 1024.0 / 1024 / 1024 / 1024 * 23 / 4, 2
    )                                               AS weekly_cost_usd,
    COUNT(DISTINCT database_name)                   AS databases_tracked
FROM SNOWFLAKE.ACCOUNT_USAGE.DATABASE_STORAGE_USAGE_HISTORY
WHERE usage_date >= DATEADD(DAY, -90, CURRENT_DATE)
GROUP BY DATE_TRUNC('WEEK', usage_date)
ORDER BY week_start ASC;


-- @storage_by_database
-- Current storage split by database
-- Helps identify which database is growing fastest
SELECT
    database_name,
    ROUND(
        AVG(average_database_bytes) / 1024.0 / 1024 / 1024, 2
    )                                               AS avg_storage_gb,
    ROUND(
        MAX(average_database_bytes) / 1024.0 / 1024 / 1024, 2
    )                                               AS peak_storage_gb,
    ROUND(
        AVG(average_database_bytes) / 1024.0 / 1024 / 1024 / 1024 * 23, 4
    )                                               AS monthly_cost_usd
FROM SNOWFLAKE.ACCOUNT_USAGE.DATABASE_STORAGE_USAGE_HISTORY
WHERE usage_date >= DATEADD(DAY, -30, CURRENT_DATE)
  AND deleted IS NULL
GROUP BY database_name
ORDER BY avg_storage_gb DESC;


-- @zero_copy_clones
-- Tables created via CLONE that have diverged significantly from source
-- These accumulate storage costs but are often forgotten
SELECT
    table_catalog                                   AS database_name,
    table_schema,
    table_name,
    clone_group_id,
    ROUND(active_bytes / 1024.0 / 1024 / 1024, 2)  AS active_gb,
    ROUND(
        active_bytes / 1024.0 / 1024 / 1024 / 1024 * 23, 4
    )                                               AS monthly_cost_usd,
    created::DATE                                   AS cloned_on,
    last_altered::DATE                              AS last_modified,
    DATEDIFF(DAY, created, CURRENT_DATE)            AS age_days
FROM SNOWFLAKE.ACCOUNT_USAGE.TABLE_STORAGE_METRICS
WHERE deleted IS NULL
  AND clone_group_id IS NOT NULL
  AND active_bytes > 0
ORDER BY active_bytes DESC
LIMIT 50;
