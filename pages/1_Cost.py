
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

st.set_page_config(page_title="Cost Intelligence", layout="wide")

if "results" not in st.session_state:
    st.warning("Run an audit from the home page first.")
    st.stop()

results = st.session_state["results"]

st.title("💸 Cost Intelligence")
st.caption("Warehouse spend, idle time, long queries, spike detection")

# ── Warehouse Spend Table ──────────────────────────────────────
st.subheader("Warehouse Spend — Last 30 Days")
spend_df = results.get("warehouse_spend")
if spend_df is not None and not spend_df.empty:
    st.dataframe(
        spend_df[["warehouse_name", "total_credits", "estimated_cost_usd", "session_count"]],
        use_container_width=True,
        column_config={
            "estimated_cost_usd": st.column_config.NumberColumn("Cost (USD)", format="$%.2f"),
            "total_credits":      st.column_config.NumberColumn("Credits Used", format="%.2f"),
        }
    )

    fig = px.bar(
        spend_df, x="warehouse_name", y="estimated_cost_usd",
        title="Cost by Warehouse",
        color="estimated_cost_usd",
        color_continuous_scale=["#39D353", "#D29922", "#F85149"],
        labels={"estimated_cost_usd": "Cost (USD)", "warehouse_name": "Warehouse"}
    )
    fig.update_layout(paper_bgcolor="#0D1117", plot_bgcolor="#161B22",
                      font_color="#E6EDF3", showlegend=False)
    st.plotly_chart(fig, use_container_width=True)

# ── Idle Warehouses ────────────────────────────────────────────
st.subheader("Idle Warehouse Analysis")
idle_df = results.get("idle_warehouses")
if idle_df is not None and not idle_df.empty:
    for _, row in idle_df.iterrows():
        color = "#F85149" if row["idle_pct"] > 50 else "#D29922"
        st.markdown(f"""
        **{row['warehouse_name']}** &nbsp;·&nbsp;
        <span style="color:{color}">{row['idle_pct']:.0f}% idle</span> &nbsp;·&nbsp;
        Wasted: **${row['wasted_cost_usd']:,.0f}**
        """, unsafe_allow_html=True)
        st.progress(int(row["idle_pct"]) / 100)

# ── Cost Spikes ────────────────────────────────────────────────
st.subheader("Cost Spikes Detected")
spike_df = results.get("cost_spikes")
if spike_df is not None and not spike_df.empty:
    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(
        x=spike_df["spend_date"], y=spike_df["daily_cost_usd"],
        mode="lines+markers", name="Spike Days",
        line=dict(color="#F85149", width=2),
        marker=dict(size=8)
    ))
    fig2.update_layout(
        title="Days with Abnormal Spend (>50% above baseline)",
        paper_bgcolor="#0D1117", plot_bgcolor="#161B22",
        font_color="#E6EDF3"
    )
    st.plotly_chart(fig2, use_container_width=True)
else:
    st.success("✅ No cost spikes detected in the last 30 days")

# ── Long Queries ───────────────────────────────────────────────
st.subheader("Long Running Queries (>5 min)")
query_df = results.get("long_queries")
if query_df is not None and not query_df.empty:
    st.dataframe(
        query_df[["user_name", "warehouse_name", "duration_minutes", "start_time"]],
        use_container_width=True,
        column_config={
            "duration_minutes": st.column_config.NumberColumn("Duration (min)", format="%.1f"),
        }
    )
else:
    st.success("✅ No long running queries found")