import streamlit as st

st.set_page_config(page_title="Governance", layout="wide")

if "results" not in st.session_state:
    st.warning("Run an audit from the home page first.")
    st.stop()

results = st.session_state["results"]

st.title("🔒 Governance Scanner")
st.caption("Privileges, auto-suspend, public role misuse")

# ── No Auto-Suspend ────────────────────────────────────────────
st.subheader("Warehouses Missing AUTO_SUSPEND")
nosus_df = results.get("no_autosuspend")
if nosus_df is not None and not nosus_df.empty:
    for _, row in nosus_df.iterrows():
        st.error(f"⚠️ **{row['warehouse_name']}** ({row['warehouse_size']}) — {row['risk_flag']}")
else:
    st.success("✅ All warehouses have AUTO_SUSPEND configured")

# ── Direct Grants ──────────────────────────────────────────────
st.subheader("Direct User Privilege Grants")
grants_df = results.get("governance_grants")
if grants_df is not None and not grants_df.empty:
    st.warning(f"Found **{len(grants_df)}** direct grants. These bypass your role hierarchy.")
    st.dataframe(grants_df, use_container_width=True)
else:
    st.success("✅ No direct user grants found")