import streamlit as st
from services.snowflake import test_connection, SnowflakeAuditRunner
from services.scorer import compute_score
from services.pdf import generate_pdf_bytes
from components.ai_chat import (
    render_score_explanation,
    render_chat,
    render_fix_script,
)

st.set_page_config(
    page_title="SnowGuardian",
    page_icon="❄️",
    layout="wide",
    initial_sidebar_state="expanded"
)



# ── Custom CSS ─────────────────────────────────────────────────
st.markdown("""
<style>
    .score-card {
        background: #161B22;
        border: 1px solid #21262D;
        border-radius: 12px;
        padding: 24px;
        text-align: center;
    }
    .score-number {
        font-size: 72px;
        font-weight: 800;
        line-height: 1;
    }
    .metric-card {
        background: #161B22;
        border: 1px solid #21262D;
        border-radius: 8px;
        padding: 16px;
    }
    .finding-red   { border-left: 4px solid #F85149; padding-left: 12px; margin: 8px 0; }
    .finding-amber { border-left: 4px solid #D29922; padding-left: 12px; margin: 8px 0; }
    .finding-green { border-left: 4px solid #39D353; padding-left: 12px; margin: 8px 0; }
    div[data-testid="metric-container"] {
        background: #161B22;
        border: 1px solid #21262D;
        border-radius: 8px;
        padding: 12px;
    }
</style>
""", unsafe_allow_html=True)


# ── Sidebar: Connection Form ───────────────────────────────────
with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/snowflake.png", width=48)
    st.title("SnowGuardian")
    st.caption("Snowflake Cost & Governance Intelligence")
    st.divider()

    st.subheader("🔌 Connect Your Account")

    with st.form("connect_form"):
        account    = st.text_input("Snowflake Account",
                                   placeholder="xy12345.us-east-1",
                                   help="Found in Admin > Accounts in Snowsight")
        username   = st.text_input("Username")
        password   = st.text_input("Password", type="password")
        warehouse  = st.text_input("Warehouse (optional)",
                                   placeholder="COMPUTE_WH")
        submitted  = st.form_submit_button("🔍 Run Audit", use_container_width=True)

    st.caption("🔒 Read-only access. Credentials never stored.")
    st.divider()
    st.caption("Questions? hello@snowguardian.io")

# ── Main Content ───────────────────────────────────────────────
audit_completed = st.session_state.get("audit_completed", False)

if not audit_completed:
    # Landing state - show form and wait for submission
    st.markdown("## ❄️ Find out what your Snowflake account is wasting")
    st.markdown("Connect your account in the sidebar to get your free health score in under 60 seconds.")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.info("💸 **Cost Intelligence**\nWarehouse spend, idle time, long queries, spike detection")
    with col2:
        st.info("🗄 **Waste Detection**\nUnused tables, dead storage, growth trends")
    with col3:
        st.info("🔒 **Governance Scanner**\nExcessive privileges, missing auto-suspend, public role misuse")

    if submitted:
        # Validate inputs
        if not account.strip():
            st.error("Please enter your Snowflake Account identifier (e.g., xy12345.us-east-1)")
            st.stop()
        if not username.strip():
            st.error("Please enter your Snowflake Username")
            st.stop()
        if not password:
            st.error("Please enter your Snowflake Password")
            st.stop()

        # ── Run Audit ──────────────────────────────────────────────────
        with st.spinner("Connecting to Snowflake..."):
            ok, err = test_connection(account, username, password)
            if not ok:
                st.error(f"Connection failed: {err}")
                st.stop()

        # Store credentials only after successful connection test
        st.session_state["sf_credentials"] = {
            "account":   account.strip(),
            "username":  username.strip(),
            "password":  password,          # never strip passwords
            "warehouse": warehouse.strip() or None,
        }

        with st.spinner("Running 8 audit queries... (usually under 30 seconds)"):
            runner  = SnowflakeAuditRunner(account, username, password, warehouse)
            results = runner.run_all()

        score = compute_score(results)

        # Store in session so pages can access it
        st.session_state["score"]   = score
        st.session_state["results"] = results
        st.session_state["account"] = account
        st.session_state["audit_completed"] = True
        st.rerun()

    else:
        st.stop()


# If audit is completed, display results
score   = st.session_state.get("score")
results = st.session_state.get("results")
account = st.session_state.get("account")
render_score_explanation(score, account)

render_fix_script(score, account)
st.divider()
render_chat(score, account)
# Safety check: ensure we have valid data
if score is None or results is None or account is None:
    st.error("Score data not available. Please run the audit again.")
    st.stop()


# ── Score Header ───────────────────────────────────────────────
def score_color(s):
    if s >= 70: return "#39D353"
    if s >= 45: return "#D29922"
    return "#F85149"

def score_label(s):
    if s >= 70: return "Healthy"
    if s >= 45: return "Needs Attention"
    return "Critical"

st.markdown(f"""
<div class="score-card">
    <div style="color: #8B949E; font-size: 14px; margin-bottom: 8px">
        SnowGuardian Score — {account}
    </div>
    <div class="score-number" style="color: {score_color(score.overall)}">
        {score.overall}
    </div>
    <div style="color: #8B949E; font-size: 13px; margin-top: 4px">/ 100 &nbsp;·&nbsp;
        <span style="color: {score_color(score.overall)}">
            {score_label(score.overall)}
        </span>
    </div>
</div>
""", unsafe_allow_html=True)

st.markdown("<br>", unsafe_allow_html=True)


# ── Sub-scores ─────────────────────────────────────────────────
c1, c2, c3 = st.columns(3)
with c1:
    st.metric("💸 Cost Health",       f"{score.cost}/100",
              delta=None, help="Based on idle %, spend spikes, long queries")
with c2:
    st.metric("🗄 Waste Health",      f"{score.waste}/100",
              help="Based on unused tables and storage growth")
with c3:
    st.metric("🔒 Governance Health", f"{score.governance}/100",
              help="Based on privileges, auto-suspend, public role grants")


# ── Savings Banner ─────────────────────────────────────────────
if score.estimated_savings_usd > 0:
    st.success(
        f"💰 **Estimated Monthly Savings Opportunity: "
        f"${score.estimated_savings_usd:,.0f}** "
        f"— based on idle warehouse time and dead storage costs"
    )


# ── Top Findings ───────────────────────────────────────────────
st.subheader("🔍 Top Findings")

severity_map = {"RED": "finding-red", "AMBER": "finding-amber", "GREEN": "finding-green"}

for finding in score.findings:
    css_class = severity_map.get(finding["severity"], "finding-amber")
    st.markdown(f"""
    <div class="{css_class}">
        <strong>{finding['title']}</strong><br>
        <span style="color: #8B949E; font-size: 13px">{finding['impact']}</span>
    </div>
    """, unsafe_allow_html=True)


# ── Key Metrics ────────────────────────────────────────────────
st.divider()
st.subheader("📊 Key Metrics")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Monthly Spend",     f"${score.monthly_spend_usd:,.0f}")
m2.metric("Avg Idle %",        f"{score.idle_pct:.0f}%")
m3.metric("Unused Tables",     score.unused_tables_count)
m4.metric("No Auto-Suspend",   score.no_autosuspend_count)


# ── Download PDF ───────────────────────────────────────────────
st.divider()
col1, col2 = st.columns([2, 1])

with col1:
    st.markdown("### 📄 Download Your Full Report")
    st.caption("Share with your CFO or engineering lead — one page, all findings.")

with col2:
    pdf_bytes = generate_pdf_bytes(score, account)
    st.download_button(
        label="⬇️ Download PDF Report",
        data=pdf_bytes,
        file_name=f"snowguardian_{account}.pdf",
        mime="application/pdf",
        use_container_width=True
    )

# ── Upgrade CTA ────────────────────────────────────────────────
st.divider()
st.markdown("""
<div style="background: #0F2A45; border: 1px solid #58A6FF;
     border-radius: 10px; padding: 24px; text-align: center;">
    <h3 style="color: #E6EDF3; margin: 0 0 8px">
        Want weekly monitoring + Slack alerts?
    </h3>
    <p style="color: #8B949E; margin: 0 0 16px">
        SnowGuardian subscription starts at $199/month
    </p>
    <a href="mailto:hello@snowguardian.io?subject=SnowGuardian Subscription"
       style="background: #58A6FF; color: white; padding: 10px 24px;
              border-radius: 6px; text-decoration: none; font-weight: 600">
        Get Started →
    </a>
</div>
""", unsafe_allow_html=True)