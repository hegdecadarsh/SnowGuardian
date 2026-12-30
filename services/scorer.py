"""
services/scorer.py
────────────────────────────────────────────────────────────────
SnowGuardian scoring engine.

Takes the raw DataFrames returned by SnowflakeAuditRunner.run_all()
and computes:
  - A score 0-100 for each of the three health domains
  - A single weighted overall SnowGuardian Score
  - A structured list of findings with severity + dollar impact
  - A structured list of recommendations ordered by ROI

Scoring philosophy:
  - Start at 100, subtract penalty points for each problem found
  - Penalties are capped so one bad finding can't crater the entire score
  - Dollar impact is always shown where possible — CFO-first language
  - Severity: RED = act today | AMBER = act this sprint | GREEN = monitor

Weights:
  Cost Health       40%   (most directly tied to money)
  Waste Health      30%   (storage is slower-burn but real)
  Governance Health 30%   (risk / compliance / SOC2)

Usage:
    from services.scorer import compute_score
    score = compute_score(runner.run_all())
    print(score.overall)        # 0-100
    print(score.findings)       # list of Finding dicts
    print(score.recommendations)  # list of Recommendation dicts
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd


# ── Config: tweak these without touching the logic ────────────
class ScoringConfig:
    # Credit pricing — override from env/customer settings
    CREDIT_COST_USD: float = 3.00
    STORAGE_COST_TB_USD: float = 23.00

    # Idle warehouse thresholds
    IDLE_PCT_CRITICAL: float = 50.0    # -25 pts
    IDLE_PCT_HIGH: float = 30.0        # -10 pts
    IDLE_PCT_MEDIUM: float = 15.0      # -5 pts

    # Spend spike thresholds
    SPIKE_PENALTY_PER_DAY: int = 5
    SPIKE_MAX_PENALTY: int = 25

    # Long query thresholds (minutes)
    LONG_QUERY_CRITICAL_MIN: float = 30.0   # -8 pts each, max -20
    LONG_QUERY_HIGH_MIN: float = 10.0       # -3 pts each, max -15
    LONG_QUERY_MAX_PENALTY: int = 25

    # Unused tables
    UNUSED_TABLE_PENALTY_EACH: int = 2
    UNUSED_TABLE_MAX_PENALTY: int = 40

    # Storage growth (MoM %)
    STORAGE_GROWTH_CRITICAL: float = 20.0   # -20 pts
    STORAGE_GROWTH_HIGH: float = 10.0       # -10 pts
    STORAGE_GROWTH_MEDIUM: float = 5.0      # -5 pts

    # Governance
    NO_AUTOSUSPEND_PENALTY_EACH: int = 8
    NO_AUTOSUSPEND_MAX_PENALTY: int = 30

    DIRECT_GRANT_PENALTY_EACH: int = 3
    DIRECT_GRANT_MAX_PENALTY: int = 25

    PUBLIC_ROLE_GRANT_PENALTY_EACH: int = 5
    PUBLIC_ROLE_GRANT_MAX_PENALTY: int = 20

    STALE_USER_PENALTY_EACH: int = 2
    STALE_USER_MAX_PENALTY: int = 15

    MFA_NOT_ENROLLED_PENALTY_EACH: int = 2
    MFA_NOT_ENROLLED_MAX_PENALTY: int = 10


CFG = ScoringConfig()


# ── Data structures ───────────────────────────────────────────

@dataclass
class Finding:
    """A single auditable finding surfaced to the user."""
    module: str           # "cost" | "waste" | "governance"
    severity: str         # "RED" | "AMBER" | "GREEN"
    title: str            # One-line description (shown in UI + PDF)
    impact: str           # Dollar or risk impact string  e.g. "$4,200 recoverable"
    detail: str           # Extra context for drill-down page
    penalty: int          # Points deducted from sub-score (for transparency)
    recommendation: str   # What to do about it


@dataclass
class Recommendation:
    """Actionable recommendation ordered by estimated ROI."""
    priority: int         # 1 = highest ROI
    title: str
    effort: str           # "Low" | "Medium" | "High"
    estimated_savings_usd: float
    sql_hint: str         # The SQL command to fix it, shown in UI
    docs_url: str         # Link to Snowflake docs


@dataclass
class ScoreResult:
    """Full output of the scoring engine — passed to PDF generator and UI."""
    # Scores
    overall: int
    cost: int
    waste: int
    governance: int

    # Key metrics (displayed as st.metric cards)
    monthly_spend_usd: float
    estimated_savings_usd: float
    idle_pct: float                    # account-wide average
    unused_tables_count: int
    unused_storage_gb: float
    no_autosuspend_count: int
    direct_grants_count: int
    stale_users_count: int
    long_queries_count: int
    spike_days_count: int
    storage_growth_pct: float          # MoM growth rate

    # Structured findings and recommendations
    findings: list[Finding] = field(default_factory=list)
    recommendations: list[Recommendation] = field(default_factory=list)

    # Score breakdown for transparency panel
    cost_penalties: dict = field(default_factory=dict)
    waste_penalties: dict = field(default_factory=dict)
    governance_penalties: dict = field(default_factory=dict)

    def score_label(self, score: Optional[int] = None) -> str:
        s = score if score is not None else self.overall
        if s >= 80: return "Excellent"
        if s >= 70: return "Healthy"
        if s >= 55: return "Fair"
        if s >= 40: return "Needs Attention"
        return "Critical"

    def score_color(self, score: Optional[int] = None) -> str:
        s = score if score is not None else self.overall
        if s >= 70: return "#39D353"   # green
        if s >= 45: return "#D29922"   # amber
        return "#F85149"               # red


# ── Main entry point ──────────────────────────────────────────

def compute_score(
    results: dict[str, pd.DataFrame],
    config: ScoringConfig = CFG,
    credit_cost: float = CFG.CREDIT_COST_USD,
) -> ScoreResult:
    """
    Main scoring function. Pass in the dict from SnowflakeAuditRunner.run_all().
    Returns a fully populated ScoreResult.
    """
    # Override credit cost if customer has a different contract rate
    config.CREDIT_COST_USD = credit_cost

    # ── Compute each domain ───────────────────────────────────
    cost_score,  cost_penalties,  cost_findings  = _score_cost(results, config)
    waste_score, waste_penalties, waste_findings = _score_waste(results, config)
    gov_score,   gov_penalties,   gov_findings   = _score_governance(results, config)

    # ── Weighted overall ──────────────────────────────────────
    overall = round(
        cost_score  * 0.40 +
        waste_score * 0.30 +
        gov_score   * 0.30
    )
    overall = max(0, min(100, overall))  # clamp 0-100

    # ── Aggregate findings ordered by severity ────────────────
    all_findings = cost_findings + waste_findings + gov_findings
    severity_order = {"RED": 0, "AMBER": 1, "GREEN": 2}
    all_findings.sort(key=lambda f: (severity_order.get(f.severity, 9), -f.penalty))

    # ── Extract key metrics ───────────────────────────────────
    spend_df      = results.get("warehouse_spend",   pd.DataFrame())
    idle_df       = results.get("idle_warehouses",   pd.DataFrame())
    unused_df     = results.get("unused_tables",     pd.DataFrame())
    nosus_df      = results.get("no_autosuspend",    pd.DataFrame())
    grants_df     = results.get("governance_grants", pd.DataFrame())
    stale_df      = results.get("stale_users",       pd.DataFrame())
    query_df      = results.get("long_queries",      pd.DataFrame())
    spike_df      = results.get("cost_spikes",       pd.DataFrame())
    storage_df    = results.get("storage_growth",    pd.DataFrame())

    monthly_spend = _safe_sum(spend_df, "estimated_cost_usd")
    idle_savings  = _safe_sum(idle_df,  "wasted_cost_usd")
    avg_idle_pct  = _safe_mean(idle_df, "idle_pct")
    unused_gb     = _safe_sum(unused_df, "size_gb")
    storage_growth_pct = _calc_storage_growth(storage_df)

    # ── Build recommendations ordered by ROI ──────────────────
    recommendations = _build_recommendations(
        results, idle_savings, unused_gb, config
    )

    return ScoreResult(
        overall=overall,
        cost=cost_score,
        waste=waste_score,
        governance=gov_score,
        monthly_spend_usd=round(monthly_spend, 2),
        estimated_savings_usd=round(idle_savings, 2),
        idle_pct=round(avg_idle_pct, 1),
        unused_tables_count=len(unused_df),
        unused_storage_gb=round(unused_gb, 2),
        no_autosuspend_count=len(nosus_df),
        direct_grants_count=len(grants_df),
        stale_users_count=len(stale_df),
        long_queries_count=len(query_df),
        spike_days_count=len(spike_df),
        storage_growth_pct=round(storage_growth_pct, 1),
        findings=all_findings,
        recommendations=recommendations,
        cost_penalties=cost_penalties,
        waste_penalties=waste_penalties,
        governance_penalties=gov_penalties,
    )


# ── Domain scorers ────────────────────────────────────────────

def _score_cost(
    results: dict,
    cfg: ScoringConfig,
) -> tuple[int, dict, list[Finding]]:
    score    = 100
    penalties = {}
    findings  = []

    # ── 1. Idle warehouse penalty ─────────────────────────────
    idle_df = results.get("idle_warehouses", pd.DataFrame())
    if not idle_df.empty:
        avg_idle = _safe_mean(idle_df, "idle_pct")

        if avg_idle >= cfg.IDLE_PCT_CRITICAL:
            p = 25
        elif avg_idle >= cfg.IDLE_PCT_HIGH:
            p = 10
        elif avg_idle >= cfg.IDLE_PCT_MEDIUM:
            p = 5
        else:
            p = 0

        score -= p
        penalties["idle_warehouse"] = p

        if p > 0:
            # Worst single warehouse for the finding title
            worst = idle_df.loc[idle_df["idle_pct"].idxmax()]
            total_wasted = _safe_sum(idle_df, "wasted_cost_usd")
            findings.append(Finding(
                module="cost",
                severity="RED" if avg_idle >= cfg.IDLE_PCT_CRITICAL else "AMBER",
                title=f"{worst['warehouse_name']} ran {worst['idle_pct']:.0f}% idle last 30 days",
                impact=f"${total_wasted:,.0f} wasted across all warehouses",
                detail=(
                    f"Account-wide average idle rate: {avg_idle:.1f}%. "
                    f"Worst offender: {worst['warehouse_name']} "
                    f"({worst['idle_pct']:.0f}% idle, "
                    f"${worst['wasted_cost_usd']:,.0f} wasted). "
                    f"Set AUTO_SUSPEND = 60 on all warehouses."
                ),
                penalty=p,
                recommendation=(
                    f"ALTER WAREHOUSE {worst['warehouse_name']} "
                    f"SET AUTO_SUSPEND = 60;"
                ),
            ))

    # ── 2. Cost spike penalty ─────────────────────────────────
    spike_df = results.get("cost_spikes", pd.DataFrame())
    if not spike_df.empty:
        p = min(len(spike_df) * cfg.SPIKE_PENALTY_PER_DAY, cfg.SPIKE_MAX_PENALTY)
        score -= p
        penalties["cost_spikes"] = p

        excess = _safe_sum(spike_df, "excess_cost_usd")
        findings.append(Finding(
            module="cost",
            severity="RED" if len(spike_df) >= 3 else "AMBER",
            title=f"Cost spike detected on {len(spike_df)} day(s) this month",
            impact=f"${excess:,.0f} excess spend above baseline",
            detail=(
                f"{len(spike_df)} days exceeded 150% of the 7-day rolling average. "
                f"Likely causes: pipeline running twice, full table scans, "
                f"forgotten warehouse left running. Check QUERY_HISTORY on spike dates."
            ),
            penalty=p,
            recommendation=(
                "SELECT query_id, user_name, total_elapsed_time, query_text\n"
                "FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY\n"
                f"WHERE DATE(start_time) IN ({_spike_dates(spike_df)})\n"
                "ORDER BY total_elapsed_time DESC LIMIT 20;"
            ),
        ))

    # ── 3. Long query penalty ─────────────────────────────────
    query_df = results.get("long_queries", pd.DataFrame())
    if not query_df.empty:
        critical_queries = query_df[query_df["duration_minutes"] >= cfg.LONG_QUERY_CRITICAL_MIN]
        high_queries     = query_df[
            (query_df["duration_minutes"] >= cfg.LONG_QUERY_HIGH_MIN) &
            (query_df["duration_minutes"] <  cfg.LONG_QUERY_CRITICAL_MIN)
        ]

        p = min(
            len(critical_queries) * 8 + len(high_queries) * 3,
            cfg.LONG_QUERY_MAX_PENALTY
        )
        score -= p
        penalties["long_queries"] = p

        if p > 0:
            worst_q = query_df.loc[query_df["duration_minutes"].idxmax()]
            findings.append(Finding(
                module="cost",
                severity="RED" if len(critical_queries) > 0 else "AMBER",
                title=f"{len(query_df)} queries ran over 5 minutes in the last 30 days",
                impact=(
                    f"Longest: {worst_q['duration_minutes']:.0f} min "
                    f"by {worst_q.get('user_name','unknown')} "
                    f"on {worst_q.get('warehouse_name','unknown')}"
                ),
                detail=(
                    f"{len(critical_queries)} queries over 30 min (critical). "
                    f"{len(high_queries)} queries 10-30 min (high). "
                    f"High partition scan % indicates missing clustering keys or "
                    f"queries scanning full tables unnecessarily."
                ),
                penalty=p,
                recommendation=(
                    "-- Add clustering key to reduce partition scans:\n"
                    "ALTER TABLE your_table CLUSTER BY (date_column);\n\n"
                    "-- Or review the worst query:\n"
                    f"-- Query ID: {worst_q.get('query_id', 'see drill-down')}"
                ),
            ))

    score = max(0, score)
    return score, penalties, findings


def _score_waste(
    results: dict,
    cfg: ScoringConfig,
) -> tuple[int, dict, list[Finding]]:
    score     = 100
    penalties = {}
    findings  = []

    # ── 1. Unused tables ──────────────────────────────────────
    unused_df = results.get("unused_tables", pd.DataFrame())
    if not unused_df.empty:
        p = min(
            len(unused_df) * cfg.UNUSED_TABLE_PENALTY_EACH,
            cfg.UNUSED_TABLE_MAX_PENALTY
        )
        score -= p
        penalties["unused_tables"] = p

        total_gb   = _safe_sum(unused_df, "size_gb")
        total_cost = _safe_sum(unused_df, "monthly_storage_cost_usd")

        findings.append(Finding(
            module="waste",
            severity="RED" if len(unused_df) > 20 else "AMBER",
            title=f"{len(unused_df)} tables untouched for 60+ days",
            impact=f"{total_gb:.1f} GB dead storage (${total_cost:,.0f}/month)",
            detail=(
                f"These tables have not been modified or read in 60+ days "
                f"but continue to incur storage charges. "
                f"Top candidate: {_top_table(unused_df)} "
                f"({_top_table_size(unused_df):.1f} GB). "
                f"Validate with data owners before dropping."
            ),
            penalty=p,
            recommendation=(
                "-- Archive to cheaper stage before dropping:\n"
                "COPY INTO @my_archive_stage/old_table\n"
                "  FROM old_table FILE_FORMAT = (TYPE = PARQUET);\n"
                "DROP TABLE old_table;"
            ),
        ))

    # ── 2. Storage growth penalty ─────────────────────────────
    storage_df = results.get("storage_growth", pd.DataFrame())
    growth_pct = _calc_storage_growth(storage_df)

    if growth_pct > 0:
        if growth_pct >= cfg.STORAGE_GROWTH_CRITICAL:
            p = 20
            sev = "RED"
        elif growth_pct >= cfg.STORAGE_GROWTH_HIGH:
            p = 10
            sev = "AMBER"
        elif growth_pct >= cfg.STORAGE_GROWTH_MEDIUM:
            p = 5
            sev = "AMBER"
        else:
            p = 0
            sev = "GREEN"

        score -= p
        penalties["storage_growth"] = p

        if p > 0:
            findings.append(Finding(
                module="waste",
                severity=sev,
                title=f"Storage growing at {growth_pct:.1f}% month-over-month",
                impact=(
                    f"At this rate, storage costs double in "
                    f"{_months_to_double(growth_pct):.0f} months"
                ),
                detail=(
                    f"90-day trend shows {growth_pct:.1f}% MoM growth. "
                    f"Common causes: no data retention policies, "
                    f"time travel set too high, or unbounded pipeline writes. "
                    f"Review DATA_RETENTION_TIME_IN_DAYS on large tables."
                ),
                penalty=p,
                recommendation=(
                    "-- Reduce time travel on large, low-priority tables:\n"
                    "ALTER TABLE large_table\n"
                    "  SET DATA_RETENTION_TIME_IN_DAYS = 1;\n\n"
                    "-- Check current retention settings:\n"
                    "SELECT table_name, retention_time\n"
                    "FROM information_schema.tables\n"
                    "ORDER BY retention_time DESC;"
                ),
            ))

    # ── 3. Zero-copy clone bloat ──────────────────────────────
    clone_df = results.get("zero_copy_clones", pd.DataFrame())
    if not clone_df.empty:
        clone_gb   = _safe_sum(clone_df, "active_gb")
        clone_cost = _safe_sum(clone_df, "monthly_cost_usd")

        p = min(len(clone_df) * 2, 15)
        score -= p
        penalties["clone_bloat"] = p

        findings.append(Finding(
            module="waste",
            severity="AMBER",
            title=f"{len(clone_df)} zero-copy clones accumulating storage",
            impact=f"{clone_gb:.1f} GB diverged ({clone_cost:,.2f}/month)",
            detail=(
                f"Clones start free but diverge as data changes. "
                f"{len(clone_df)} clones have diverged significantly. "
                f"Dev/test clones are the usual culprit. "
                f"Drop clones that are no longer needed."
            ),
            penalty=p,
            recommendation=(
                "-- List all clones with age:\n"
                "SELECT table_name, clone_group_id, created\n"
                "FROM SNOWFLAKE.ACCOUNT_USAGE.TABLE_STORAGE_METRICS\n"
                "WHERE clone_group_id IS NOT NULL AND deleted IS NULL\n"
                "ORDER BY active_bytes DESC;"
            ),
        ))

    score = max(0, score)
    return score, penalties, findings


def _score_governance(
    results: dict,
    cfg: ScoringConfig,
) -> tuple[int, dict, list[Finding]]:
    score     = 100
    penalties = {}
    findings  = []

    # ── 1. Warehouses with no AUTO_SUSPEND ────────────────────
    nosus_df = results.get("no_autosuspend", pd.DataFrame())
    if not nosus_df.empty:
        # Critical-only rows get double penalty
        critical = nosus_df[nosus_df["risk_level"].str.startswith("CRITICAL")]
        high     = nosus_df[nosus_df["risk_level"].str.startswith("HIGH")]

        p = min(
            len(critical) * cfg.NO_AUTOSUSPEND_PENALTY_EACH +
            len(high)     * (cfg.NO_AUTOSUSPEND_PENALTY_EACH // 2),
            cfg.NO_AUTOSUSPEND_MAX_PENALTY
        )
        score -= p
        penalties["no_autosuspend"] = p

        names = ", ".join(nosus_df["warehouse_name"].head(3).tolist())
        findings.append(Finding(
            module="governance",
            severity="RED" if len(critical) > 0 else "AMBER",
            title=f"{len(nosus_df)} warehouse(s) missing AUTO_SUSPEND",
            impact="Runaway spend risk — warehouse runs forever after last query",
            detail=(
                f"Affected warehouses: {names}{'...' if len(nosus_df) > 3 else ''}. "
                f"{len(critical)} are CRITICAL (no suspend at all). "
                f"Best practice: AUTO_SUSPEND = 60 for all non-production warehouses."
            ),
            penalty=p,
            recommendation=(
                "-- Fix all at once (adjust names):\n"
                + "\n".join([
                    f"ALTER WAREHOUSE {row['warehouse_name']} SET AUTO_SUSPEND = 60;"
                    for _, row in nosus_df.head(5).iterrows()
                ])
            ),
        ))

    # ── 2. Direct user grants ─────────────────────────────────
    grants_df = results.get("governance_grants", pd.DataFrame())
    if not grants_df.empty:
        p = min(
            len(grants_df) * cfg.DIRECT_GRANT_PENALTY_EACH,
            cfg.DIRECT_GRANT_MAX_PENALTY
        )
        score -= p
        penalties["direct_grants"] = p

        high_risk = grants_df[grants_df.get("risk_level", pd.Series()).str.startswith("HIGH")]

        findings.append(Finding(
            module="governance",
            severity="RED" if len(high_risk) > 0 else "AMBER",
            title=f"{len(grants_df)} direct privilege grants to users detected",
            impact="Bypasses role hierarchy — instant SOC2 CC6.3 finding",
            detail=(
                f"{len(high_risk)} grants are HIGH risk (OWNERSHIP or ALL PRIVILEGES). "
                f"Direct grants are invisible to standard role audits and nearly "
                f"impossible to govern at scale. All access should flow through roles."
            ),
            penalty=p,
            recommendation=(
                "-- Revoke direct grants, replace with role-based access:\n"
                "REVOKE <privilege> ON <object> FROM USER <username>;\n"
                "GRANT <privilege> ON <object> TO ROLE <appropriate_role>;\n"
                "GRANT ROLE <appropriate_role> TO USER <username>;"
            ),
        ))

    # ── 3. PUBLIC role grants ─────────────────────────────────
    public_df = results.get("public_role_grants", pd.DataFrame())
    if not public_df.empty:
        p = min(
            len(public_df) * cfg.PUBLIC_ROLE_GRANT_PENALTY_EACH,
            cfg.PUBLIC_ROLE_GRANT_MAX_PENALTY
        )
        score -= p
        penalties["public_role"] = p

        critical_public = public_df[
            public_df.get("risk_level", pd.Series("", index=public_df.index))
            .str.startswith("CRITICAL")
        ] if "risk_level" in public_df.columns else pd.DataFrame()

        findings.append(Finding(
            module="governance",
            severity="RED" if len(critical_public) > 0 else "AMBER",
            title=f"{len(public_df)} privilege(s) granted to PUBLIC role",
            impact="Every user in account has these privileges — including service accounts",
            detail=(
                f"PUBLIC role grants are implicitly given to every current and "
                f"future user. {len(critical_public)} are CRITICAL severity. "
                f"This is a common SOC2 audit failure point."
            ),
            penalty=p,
            recommendation=(
                "-- Review and revoke PUBLIC role grants:\n"
                "SELECT privilege, granted_on, name\n"
                "FROM SNOWFLAKE.ACCOUNT_USAGE.GRANTS_TO_ROLES\n"
                "WHERE grantee_name = 'PUBLIC' AND deleted_on IS NULL;\n\n"
                "-- Then revoke each:\n"
                "REVOKE <privilege> ON <object> FROM ROLE PUBLIC;"
            ),
        ))

    # ── 4. Stale users ────────────────────────────────────────
    stale_df = results.get("stale_users", pd.DataFrame())
    if not stale_df.empty:
        p = min(
            len(stale_df) * cfg.STALE_USER_PENALTY_EACH,
            cfg.STALE_USER_MAX_PENALTY
        )
        score -= p
        penalties["stale_users"] = p

        never_logged = stale_df[stale_df.get("risk_level", pd.Series()).str.startswith("CRITICAL")]

        findings.append(Finding(
            module="governance",
            severity="AMBER",
            title=f"{len(stale_df)} active users haven't logged in for 90+ days",
            impact=f"{len(never_logged)} accounts have NEVER been used",
            detail=(
                f"Stale accounts are a common attack surface. "
                f"If the account is for an ex-employee, it must be disabled immediately. "
                f"Coordinate with HR/IT for offboarding process."
            ),
            penalty=p,
            recommendation=(
                "-- Disable stale users (confirm with manager first):\n"
                "ALTER USER <username> SET DISABLED = TRUE;\n\n"
                "-- Or list all for review:\n"
                "SELECT name, last_success_login, default_role\n"
                "FROM SNOWFLAKE.ACCOUNT_USAGE.USERS\n"
                "WHERE DATEDIFF(DAY, last_success_login, CURRENT_DATE) > 90\n"
                "  AND disabled = FALSE AND deleted_on IS NULL;"
            ),
        ))

    # ── 5. MFA not enrolled ───────────────────────────────────
    mfa_df = results.get("mfa_not_enrolled", pd.DataFrame())
    if not mfa_df.empty:
        p = min(
            len(mfa_df) * cfg.MFA_NOT_ENROLLED_PENALTY_EACH,
            cfg.MFA_NOT_ENROLLED_MAX_PENALTY
        )
        score -= p
        penalties["mfa_not_enrolled"] = p

        findings.append(Finding(
            module="governance",
            severity="AMBER",
            title=f"{len(mfa_df)} users have password auth with no MFA",
            impact="Password-only accounts are vulnerable to credential stuffing attacks",
            detail=(
                f"{len(mfa_df)} users authenticate with username/password only — "
                f"no Duo MFA and no RSA key-pair. "
                f"Enforce MFA via AUTHENTICATION POLICY or migrate to SSO."
            ),
            penalty=p,
            recommendation=(
                "-- Enforce MFA via authentication policy (Snowflake Enterprise+):\n"
                "CREATE AUTHENTICATION POLICY require_mfa\n"
                "  MFA_ENROLLMENT = REQUIRED;\n\n"
                "ALTER ACCOUNT SET AUTHENTICATION POLICY require_mfa;"
            ),
        ))

    score = max(0, score)
    return score, penalties, findings


# ── Recommendations engine ────────────────────────────────────

def _build_recommendations(
    results: dict,
    idle_savings: float,
    unused_gb: float,
    cfg: ScoringConfig,
) -> list[Recommendation]:
    """
    Build an ordered list of recommendations by estimated ROI.
    Highest dollar impact = Priority 1.
    """
    recs = []
    priority = 1

    idle_df  = results.get("idle_warehouses", pd.DataFrame())
    nosus_df = results.get("no_autosuspend",  pd.DataFrame())
    unused_df = results.get("unused_tables",  pd.DataFrame())

    # 1. Set AUTO_SUSPEND on idle warehouses
    if not idle_df.empty and idle_savings > 0:
        recs.append(Recommendation(
            priority=priority,
            title="Set AUTO_SUSPEND = 60 on all idle warehouses",
            effort="Low",
            estimated_savings_usd=round(idle_savings * 0.7, 2),  # conservative 70%
            sql_hint="\n".join([
                f"ALTER WAREHOUSE {row['warehouse_name']} SET AUTO_SUSPEND = 60;"
                for _, row in idle_df.head(5).iterrows()
            ]),
            docs_url="https://docs.snowflake.com/en/sql-reference/sql/alter-warehouse",
        ))
        priority += 1

    # 2. Fix warehouses with no AUTO_SUSPEND at all (highest risk)
    critical_nosus = nosus_df[
        nosus_df["risk_level"].str.startswith("CRITICAL")
    ] if not nosus_df.empty and "risk_level" in nosus_df.columns else pd.DataFrame()

    if not critical_nosus.empty:
        recs.append(Recommendation(
            priority=priority,
            title=f"Emergency: {len(critical_nosus)} warehouse(s) have NO auto-suspend",
            effort="Low",
            estimated_savings_usd=0.0,  # hard to estimate without usage data
            sql_hint="\n".join([
                f"ALTER WAREHOUSE {row['warehouse_name']} SET AUTO_SUSPEND = 60;"
                for _, row in critical_nosus.iterrows()
            ]),
            docs_url="https://docs.snowflake.com/en/sql-reference/sql/alter-warehouse",
        ))
        priority += 1

    # 3. Archive/drop unused tables
    if not unused_df.empty:
        unused_cost = _safe_sum(unused_df, "monthly_storage_cost_usd")
        recs.append(Recommendation(
            priority=priority,
            title=f"Archive or drop {len(unused_df)} unused tables",
            effort="Medium",
            estimated_savings_usd=round(unused_cost, 2),
            sql_hint=(
                "-- Step 1: confirm no hidden dependencies\n"
                "SELECT * FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY\n"
                "WHERE objects_accessed LIKE '%<table_name>%'\n"
                "  AND query_start_time > DATEADD(DAY, -90, CURRENT_DATE);\n\n"
                "-- Step 2: archive then drop\n"
                "COPY INTO @archive_stage/<table_name>\n"
                "  FROM <table_name> FILE_FORMAT = (TYPE = PARQUET);\n"
                "DROP TABLE <table_name>;"
            ),
            docs_url="https://docs.snowflake.com/en/sql-reference/sql/drop-table",
        ))
        priority += 1

    # 4. Downsize over-provisioned warehouses
    if not idle_df.empty:
        over_provisioned = idle_df[idle_df["idle_pct"] >= 70]
        if not over_provisioned.empty:
            recs.append(Recommendation(
                priority=priority,
                title=f"Consider downsizing {len(over_provisioned)} over-provisioned warehouse(s)",
                effort="Medium",
                estimated_savings_usd=round(
                    _safe_sum(over_provisioned, "total_cost_usd") * 0.4, 2
                ),
                sql_hint="\n".join([
                    f"-- {row['warehouse_name']}: currently {row.get('warehouse_size','?')}\n"
                    f"ALTER WAREHOUSE {row['warehouse_name']} SET WAREHOUSE_SIZE = 'SMALL';"
                    for _, row in over_provisioned.head(3).iterrows()
                ]),
                docs_url="https://docs.snowflake.com/en/sql-reference/sql/alter-warehouse",
            ))
            priority += 1

    return sorted(recs, key=lambda r: r.priority)


# ── Utility helpers ───────────────────────────────────────────

def _safe_sum(df: pd.DataFrame, col: str) -> float:
    if df is None or df.empty or col not in df.columns:
        return 0.0
    return float(df[col].fillna(0).sum())


def _safe_mean(df: pd.DataFrame, col: str) -> float:
    if df is None or df.empty or col not in df.columns:
        return 0.0
    return float(df[col].fillna(0).mean())


def _calc_storage_growth(storage_df: pd.DataFrame) -> float:
    """Compute MoM storage growth % from weekly trend data."""
    if storage_df is None or storage_df.empty or len(storage_df) < 2:
        return 0.0
    if "total_storage_gb" not in storage_df.columns:
        return 0.0
    first = float(storage_df.iloc[0]["total_storage_gb"])
    last  = float(storage_df.iloc[-1]["total_storage_gb"])
    if first <= 0:
        return 0.0
    weeks = max(len(storage_df), 1)
    # Annualise to monthly: (last/first)^(4/weeks) - 1
    monthly_growth = (last / first) ** (4.0 / weeks) - 1
    return round(monthly_growth * 100, 1)


def _months_to_double(monthly_growth_pct: float) -> float:
    """Rule of 72: months until storage bill doubles."""
    if monthly_growth_pct <= 0:
        return float("inf")
    return 72.0 / monthly_growth_pct


def _spike_dates(spike_df: pd.DataFrame) -> str:
    """Format spike dates as SQL IN list."""
    if "spend_date" not in spike_df.columns:
        return "''"
    dates = spike_df["spend_date"].astype(str).head(5).tolist()
    return ", ".join(f"'{d}'" for d in dates)


def _top_table(df: pd.DataFrame) -> str:
    if df.empty or "table_name" not in df.columns:
        return "unknown"
    return str(df.loc[df["size_gb"].idxmax(), "table_name"])


def _top_table_size(df: pd.DataFrame) -> float:
    if df.empty or "size_gb" not in df.columns:
        return 0.0
    return float(df["size_gb"].max())