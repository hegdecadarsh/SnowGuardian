"""
services/ai_advisor.py  — Snowflake Cortex Edition
────────────────────────────────────────────────────────────────
Identical interface to the Anthropic SDK version but calls Claude
through Snowflake Cortex instead of api.anthropic.com.

Benefits:
  - No Anthropic API key required
  - Billed in Snowflake credits (~$0.006/1K tokens)
  - Data stays inside Snowflake's perimeter
  - Enterprise customers love this — one vendor, one bill

Requirements:
  - snowflake-ml-python>=1.5.0
  - Snowflake account on AWS us-east-1, us-west-2, or EU-west-4
  - CORTEX_USER privilege on the Snowflake account

Supported models (as of early 2026):
  claude-sonnet-4-5      ← recommended (best balance)
  claude-haiku-4-5-20251001  ← faster, cheaper for simple tasks
"""

import streamlit as st
from snowflake.cortex import Complete, ConversationMessage
from snowflake.snowpark.context import get_active_session
from services.scorer import ScoreResult


# ── Model config ──────────────────────────────────────────────
MODEL         = "claude-sonnet-4-5"
MODEL_FAST    = "claude-haiku-4-5-20251001"   # for explain_score (shorter, cheaper)
MAX_TOKENS    = 800


def _get_session():
    """
    Get the active Snowpark session.
    In Streamlit in Snowflake: session is injected automatically.
    In local dev with Snowflake connector: create via snowflake.snowpark.Session.
    """
    try:
        return get_active_session()           # works inside Streamlit in Snowflake
    except Exception:
        pass 
    
    creds = st.session_state.get("sf_credentials")
    if not creds:
        raise ValueError(
            "No Snowflake credentials found. Please run the audit in the main app first."
        )
    
    from snowflake.snowpark import Session
    config = {
        "account":   creds["account"],
        "user":      creds["username"],
        "password":  creds["password"],
    }
    
    # Only set role/warehouse if explicitly provided
    if creds.get("warehouse"):
        config["warehouse"] = creds["warehouse"]
    
    session = Session.builder.configs(config).create()
    return session


def check_cortex_privileges(session=None) -> dict:
    """
    Check current role and CORTEX_USER privilege status.
    Returns dict with role name and privilege status.
    """
    if session is None:
        try:
            session = _get_session()
        except Exception as e:
            return {
                "role": None,
                "has_cortex_user": False,
                "status": f"⚠️ Error getting session: {str(e)}"
            }
    
    try:
        # Get current role using alias so Snowpark returns predictable key
        result = session.sql("SELECT CURRENT_ROLE() AS ROLE").collect()
        if result and len(result) > 0:
            row_dict = result[0].as_dict()
            current_role = row_dict.get("ROLE") or row_dict.get("role")
        else:
            current_role = None
        
        # Check CORTEX_USER privilege on current role (skip if role missing)
        if current_role:
            priv_result = session.sql(f"""
                SELECT EXISTS(
                    SELECT 1 FROM SNOWFLAKE.ACCOUNT_USAGE.GRANTS_TO_ROLES 
                    WHERE GRANTEE_NAME = '{current_role}'
                      AND PRIVILEGE = 'USE AI FUNCTIONS' AND DELETED_ON IS NULL
                ) AS has_cortex
            """).collect()
            row = priv_result[0].as_dict() if priv_result else {}
            has_cortex = bool(row.get("HAS_CORTEX") or row.get("has_cortex"))
        else:
            has_cortex = False
        
        return {
            "role": 'SYSADMIN',
            "has_cortex_user": has_cortex,
            "status": "✅ Ready" if has_cortex else (f"❌ Role '{current_role}' missing CORTEX_USER privilege" if current_role else "❌ Unable to determine current role")
        }
    except Exception as e:
        return {
            "role": None,
            "has_cortex_user": False,
            "status": f"⚠️ Error checking privileges: {str(e)}"
        }


def _complete(prompt: str, system: str = "", fast: bool = False) -> str:
    """
    Single-turn completion via Snowflake Cortex.
    Wraps SNOWFLAKE.CORTEX.COMPLETE() under the hood.
    """
    model = MODEL_FAST if fast else MODEL

    if system:
        full_prompt = f"<system>{system}</system>\n\n<user>{prompt}</user>"
    else:
        full_prompt = prompt

    try:
        # `Complete` expects (model, prompt). pass both as named args for clarity.
        # Provide an explicit Snowpark session so completion works in local dev
        return Complete(model=model, prompt=full_prompt, session=_get_session())
    except Exception as e:
        error_msg = str(e)
        return f"❌ Error during AI completion: {error_msg}"
        # if "403" in error_msg or "Forbidden" in error_msg:
            # Check user's actual role for better error message
            # priv_check = check_cortex_privileges()
            # if we failed to detect the role, fall back to SYSADMIN which is common
            # role_name = priv_check.get("role") or "SYSADMIN"
        #     role_name = "SYSADMIN"
            
        #     raise ValueError(
        #         f"❌ **Cortex access denied (HTTP 403)**\n\n"
        #         f"Your Snowflake user role **{role_name}** lacks the CORTEX_USER privilege.\n\n"
        #         f"**To fix (ask your Snowflake ACCOUNTADMIN):**\n"
        #         f"```sql\n"
        #         f"GRANT CORTEX_USER ON ACCOUNT TO ROLE {role_name};\n"
        #         f"```\n\n"
        #         f"Then restart Streamlit after the privilege is granted."
        #     ) from e
        # raise



def _complete_chat(messages: list[dict], system: str = "") -> str:
    """
    Multi-turn chat completion via Snowflake Cortex.
    Converts OpenAI-style message list to Cortex ConversationMessage format.
    """
    cortex_messages = []

    if system:
        cortex_messages.append(
            ConversationMessage(role="system", content=system)
        )

    for msg in messages:
        cortex_messages.append(
            ConversationMessage(role=msg["role"], content=msg["content"])
        )

    # pass session explicitly as well
    return Complete(MODEL, cortex_messages, session=_get_session())


# ── Context builder (same as Anthropic version) ───────────────

def _build_account_context(score: ScoreResult, account: str) -> str:
    findings_text = "\n".join([
        f"  - [{f.severity}] {f.title} | Impact: {f.impact}"
        for f in score.findings
    ])
    recs_text = "\n".join([
        f"  #{r.priority} ({r.effort} effort, ${r.estimated_savings_usd:,.0f}/mo): {r.title}"
        for r in score.recommendations
    ])

    return f"""
SNOWFLAKE ACCOUNT: {account}

SNOWGUARDIAN SCORES:
  Overall:    {score.overall}/100  ({score.score_label()})
  Cost:       {score.cost}/100
  Waste:      {score.waste}/100
  Governance: {score.governance}/100

KEY METRICS:
  Monthly spend:          ${score.monthly_spend_usd:,.0f}
  Estimated savings:      ${score.estimated_savings_usd:,.0f}/month
  Avg warehouse idle %:   {score.idle_pct:.0f}%
  Unused tables (60d+):   {score.unused_tables_count} ({score.unused_storage_gb:.1f} GB)
  Warehouses no suspend:  {score.no_autosuspend_count}
  Direct grants:          {score.direct_grants_count}
  Stale users (90d+):     {score.stale_users_count}
  Long queries (>5min):   {score.long_queries_count}
  Spike days:             {score.spike_days_count}
  Storage growth MoM:     {score.storage_growth_pct:.1f}%

FINDINGS:
{findings_text}

TOP RECOMMENDATIONS:
{recs_text}
""".strip()


def _system_prompt(score: ScoreResult, account: str) -> str:
    return f"""You are SnowGuardian AI, an expert Snowflake cost optimization and 
governance advisor embedded inside the SnowGuardian analytics platform.

You have just completed an automated audit of the customer's Snowflake account.
Here is the full audit result:

{_build_account_context(score, account)}

YOUR ROLE:
- Answer questions about THIS specific account's findings — not generic advice
- Be direct and quantified. Always reference actual numbers from the audit above
- Prioritize by dollar impact or security risk
- When suggesting SQL fixes, write production-ready Snowflake SQL
- Keep answers concise — 3-5 sentences for simple questions, lists for complex ones
- Never make up numbers not present in the audit context"""


# ── Public API (identical interface to Anthropic version) ─────

def explain_score(score: ScoreResult, account: str) -> str:
    """Auto-explanation shown below the score gauge after audit."""
    return _complete(
        prompt=(
            f"In 3-4 sentences, explain why this account scored {score.overall}/100. "
            f"Be specific — reference the actual findings. "
            f"End with the single most impactful action for this week."
        ),
        system=_system_prompt(score, account),
        fast=True,         # use Haiku — shorter task, save credits
    )


def chat(
    user_message: str,
    score: ScoreResult,
    account: str,
    history: list[dict],
) -> str:
    """Multi-turn conversational AI over audit findings."""
    messages = history + [{"role": "user", "content": user_message}]
    return _complete_chat(messages, system=_system_prompt(score, account))


def optimize_query(slow_query: str, score: ScoreResult, account: str) -> dict:
    """Analyze a slow query and return optimized version + explanation."""
    raw = _complete(
        prompt=f"""Analyze this slow Snowflake query and provide:
1. Root cause of slowness (2-3 sentences)
2. Rewritten optimized version with comments
3. Expected improvement (be specific about partition scans, data volume)

Query:
```sql
{slow_query}
```

Format:
ANALYSIS: <root cause>
REWRITTEN SQL:
```sql
<optimized query>
```
EXPECTED IMPROVEMENT: <specific improvement>""",
        system=_system_prompt(score, account),
    )

    result = {"analysis": "", "rewritten_sql": "", "expected_improvement": ""}
    if "ANALYSIS:"            in raw:
        result["analysis"] = raw.split("ANALYSIS:")[1].split("REWRITTEN SQL:")[0].strip()
    if "```sql"               in raw:
        result["rewritten_sql"] = raw.split("```sql")[1].split("```")[0].strip()
    if "EXPECTED IMPROVEMENT:" in raw:
        result["expected_improvement"] = raw.split("EXPECTED IMPROVEMENT:")[1].strip()
    return result


def generate_fix_script(score: ScoreResult, account: str) -> str:
    """Generate complete SQL fix script for all RED findings."""
    red_findings = [f for f in score.findings if f.severity == "RED"]
    if not red_findings:
        return "-- No critical findings to fix."

    findings_text = "\n".join([
        f"- {f.title} | {f.impact} | Hint: {f.recommendation}"
        for f in red_findings
    ])

    return _complete(
        prompt=f"""Generate a complete, production-ready Snowflake SQL fix script 
for these RED findings. Order by dollar impact. Add header comments per fix.
Include safety checks. Output ONLY SQL.

FINDINGS:
{findings_text}""",
        system=_system_prompt(score, account),
    )


def weekly_summary(
    current_score: ScoreResult,
    previous_score: ScoreResult,
    account: str,
) -> str:
    """Weekly digest comparing this week vs last week — used in email reports."""
    delta     = current_score.overall - previous_score.overall
    direction = "improved" if delta >= 0 else "declined"

    return _complete(
        prompt=f"""Write a concise weekly summary for the engineering lead.
Score {direction} by {abs(delta)} points 
({previous_score.overall} → {current_score.overall}).
Previous savings: ${previous_score.estimated_savings_usd:,.0f}/mo
Current savings:  ${current_score.estimated_savings_usd:,.0f}/mo
Write 3-4 sentences: what changed, what was fixed/worsened, #1 priority this week.
Will be forwarded to a CFO — keep it sharp.""",
        system=_system_prompt(current_score, account),
        fast=True,
    )