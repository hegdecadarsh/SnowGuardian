-- ============================================================
-- SnowGuardian · Governance Scanner Queries
-- All queries run against SNOWFLAKE.ACCOUNT_USAGE (read-only)
-- Findings map to SOC2 CC6, HIPAA, and ISO 27001 controls
-- ============================================================


-- @no_autosuspend
-- Warehouses with missing or excessively long AUTO_SUSPEND
-- A warehouse left running 24/7 with no queries = pure waste
-- SOC2 relevance: CC6.1 (logical access), cost governance
SELECT
    name                                            AS warehouse_name,
    size                                            AS warehouse_size,
    auto_suspend,
    auto_resume,
    state,
    type                                            AS warehouse_type,
    max_cluster_count,
    min_cluster_count,
    CASE
        WHEN auto_suspend IS NULL
          OR auto_suspend = 0       THEN 'CRITICAL — No Auto Suspend'
        WHEN auto_suspend > 3600    THEN 'HIGH — Suspends after 60+ min'
        WHEN auto_suspend > 600     THEN 'MEDIUM — Suspends after 10+ min'
        ELSE                             'OK'
    END                                             AS risk_level,
    CASE
        WHEN auto_suspend IS NULL OR auto_suspend = 0
            THEN 'Warehouse will never stop. Set AUTO_SUSPEND = 60'
        WHEN auto_suspend > 3600
            THEN 'Too long. Recommend AUTO_SUSPEND <= 300 (5 min)'
        WHEN auto_suspend > 600
            THEN 'Consider reducing to AUTO_SUSPEND = 60-300'
        ELSE 'Configured correctly'
    END                                             AS recommendation
FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSES
WHERE deleted IS NULL
  AND (
        auto_suspend IS NULL
        OR auto_suspend = 0
        OR auto_suspend > 600       -- flag anything over 10 minutes
  )
ORDER BY
    CASE risk_level
        WHEN 'CRITICAL — No Auto Suspend'   THEN 1
        WHEN 'HIGH — Suspends after 60+ min' THEN 2
        WHEN 'MEDIUM — Suspends after 10+ min' THEN 3
        ELSE 4
    END,
    size DESC;


-- @governance_grants
-- Direct privilege grants to users (bypasses role hierarchy)
-- Best practice: grant to roles, not directly to users
-- SOC2 relevance: CC6.3 (access provisioning), audit trail
SELECT
    grantee_name                                    AS username,
    privilege,
    granted_on                                      AS object_type,
    name                                            AS object_name,
    grant_option,
    granted_by,
    created_on::DATE                                AS grant_date,
    DATEDIFF(DAY, created_on, CURRENT_DATE)        AS days_since_granted,
    CASE
        WHEN grant_option = 'true'
            THEN 'HIGH — Can grant this privilege to others'
        WHEN privilege IN ('OWNERSHIP', 'ALL PRIVILEGES')
            THEN 'HIGH — Broad privilege'
        WHEN privilege IN ('CREATE', 'MODIFY', 'DELETE')
            THEN 'MEDIUM — Write access'
        ELSE 'LOW — Read access'
    END                                             AS risk_level
FROM SNOWFLAKE.ACCOUNT_USAGE.GRANTS_TO_USERS
WHERE deleted_on IS NULL
ORDER BY
    CASE risk_level
        WHEN 'HIGH — Can grant this privilege to others' THEN 1
        WHEN 'HIGH — Broad privilege'                    THEN 2
        WHEN 'MEDIUM — Write access'                     THEN 3
        ELSE 4
    END,
    created_on DESC;


-- @public_role_grants
-- Privileges granted to the PUBLIC role
-- PUBLIC = every user in the account, including service accounts
-- Anything here is implicitly granted to every current and future user
-- SOC2 relevance: CC6.3, principle of least privilege
SELECT
    privilege,
    granted_on                                      AS object_type,
    name                                            AS object_name,
    grant_option,
    granted_by,
    created_on::DATE                                AS grant_date,
    CASE
        WHEN privilege IN ('OWNERSHIP', 'ALL PRIVILEGES', 'CREATE')
            THEN 'CRITICAL — Overly permissive on PUBLIC role'
        WHEN privilege IN ('MODIFY', 'DELETE', 'TRUNCATE', 'INSERT', 'UPDATE')
            THEN 'HIGH — Write access for all users'
        WHEN privilege IN ('SELECT', 'REFERENCES', 'USAGE')
            THEN 'MEDIUM — All users can read this object'
        ELSE 'LOW'
    END                                             AS risk_level,
    'Revoke from PUBLIC, grant to specific roles instead' AS recommendation
FROM SNOWFLAKE.ACCOUNT_USAGE.GRANTS_TO_ROLES
WHERE grantee_name = 'PUBLIC'
  AND deleted_on   IS NULL
ORDER BY
    CASE risk_level
        WHEN 'CRITICAL — Overly permissive on PUBLIC role' THEN 1
        WHEN 'HIGH — Write access for all users'           THEN 2
        WHEN 'MEDIUM — All users can read this object'     THEN 3
        ELSE 4
    END,
    created_on DESC;


-- @stale_users
-- Users who have not logged in for 90+ days but still have active accounts
-- Stale accounts are a common attack vector and SOC2 finding
-- SOC2 relevance: CC6.2 (user lifecycle management)
SELECT
    name                                            AS username,
    login_name,
    display_name,
    email,
    default_role,
    default_warehouse,
    last_success_login::DATE                        AS last_login,
    DATEDIFF(DAY, last_success_login, CURRENT_DATE) AS days_since_login,
    has_password,
    has_rsa_public_key,
    disabled,
    CASE
        WHEN last_success_login IS NULL
            THEN 'CRITICAL — Never logged in'
        WHEN DATEDIFF(DAY, last_success_login, CURRENT_DATE) > 180
            THEN 'HIGH — No login in 180+ days'
        WHEN DATEDIFF(DAY, last_success_login, CURRENT_DATE) > 90
            THEN 'MEDIUM — No login in 90+ days'
        ELSE 'OK'
    END                                             AS risk_level,
    CASE
        WHEN last_success_login IS NULL
            THEN 'Disable or remove — account never used'
        WHEN DATEDIFF(DAY, last_success_login, CURRENT_DATE) > 180
            THEN 'Disable immediately, confirm with manager before deleting'
        ELSE 'Review with manager — consider disabling'
    END                                             AS recommendation
FROM SNOWFLAKE.ACCOUNT_USAGE.USERS
WHERE deleted_on IS NULL
  AND disabled    = FALSE
  AND (
        last_success_login IS NULL
        OR DATEDIFF(DAY, last_success_login, CURRENT_DATE) > 90
  )
ORDER BY
    CASE risk_level
        WHEN 'CRITICAL — Never logged in'      THEN 1
        WHEN 'HIGH — No login in 180+ days'    THEN 2
        WHEN 'MEDIUM — No login in 90+ days'   THEN 3
        ELSE 4
    END,
    days_since_login DESC NULLS FIRST;


-- @excessive_role_grants
-- Roles with a very large number of privileges — potential over-provisioning
-- Useful for identifying "god roles" that need to be split
-- SOC2 relevance: CC6.3, least privilege
SELECT
    grantee_name                                    AS role_name,
    COUNT(*)                                        AS total_privileges,
    COUNT(DISTINCT granted_on)                      AS object_types_granted,
    COUNT(DISTINCT name)                            AS objects_granted_on,
    SUM(CASE WHEN privilege = 'OWNERSHIP'       THEN 1 ELSE 0 END) AS ownership_count,
    SUM(CASE WHEN privilege = 'ALL PRIVILEGES'  THEN 1 ELSE 0 END) AS all_priv_count,
    SUM(CASE WHEN grant_option = 'true'         THEN 1 ELSE 0 END) AS can_regrant_count,
    CASE
        WHEN COUNT(*) > 100 THEN 'HIGH — Extremely broad role'
        WHEN COUNT(*) > 50  THEN 'MEDIUM — Review for over-provisioning'
        ELSE 'OK'
    END                                             AS risk_level
FROM SNOWFLAKE.ACCOUNT_USAGE.GRANTS_TO_ROLES
WHERE deleted_on IS NULL
  AND grantee_name NOT IN ('ACCOUNTADMIN', 'SYSADMIN', 'SECURITYADMIN', 'USERADMIN', 'PUBLIC')
GROUP BY grantee_name
HAVING COUNT(*) > 20                               -- only surface roles with many grants
ORDER BY total_privileges DESC
LIMIT 25;


-- @mfa_not_enrolled
-- Users without MFA enabled who have password-based authentication
-- Password-only accounts are high-risk without a second factor
-- SOC2 relevance: CC6.1 (MFA requirement)
SELECT
    name                                            AS username,
    login_name,
    email,
    default_role,
    last_success_login::DATE                        AS last_login,
    has_password,
    has_rsa_public_key,
    'Enable MFA or switch to SSO/key-pair auth'    AS recommendation,
    'MEDIUM — No second factor on password account' AS risk_level
FROM SNOWFLAKE.ACCOUNT_USAGE.USERS
WHERE deleted_on          IS NULL
  AND disabled             = FALSE
  AND has_password         = TRUE
  AND ext_authn_duo        = FALSE                  -- Duo MFA not enrolled
  AND has_rsa_public_key   = FALSE                  -- no key-pair either
ORDER BY last_success_login DESC NULLS LAST;
