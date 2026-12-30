import streamlit as st
import plotly.express as px

st.set_page_config(page_title="Waste Detection", layout="wide")

if "results" not in st.session_state:
    st.warning("Run an audit from the home page first.")
    st.stop()

results = st.session_state["results"]

st.title("🗄 Waste Detection")
st.caption("Unused tables, dead storage, growth trends")

# ── Unused Tables ──────────────────────────────────────────────
st.subheader("Unused Tables (60+ Days No Access)")
unused_df = results.get("unused_tables")
if unused_df is not None and not unused_df.empty:
    total_gb   = unused_df["size_gb"].sum()
    total_cost = unused_df["monthly_storage_cost_usd"].sum()

    col1, col2, col3 = st.columns(3)
    col1.metric("Unused Tables",    len(unused_df))
    col2.metric("Total Dead Storage", f"{total_gb:.1f} GB")
    col3.metric("Monthly Cost",     f"${total_cost:,.0f}")

    st.dataframe(
        unused_df[["table_schema", "table_name", "size_gb",
                   "monthly_storage_cost_usd", "days_since_modified"]],
        use_container_width=True,
        column_config={
            "size_gb":                  st.column_config.NumberColumn("Size (GB)", format="%.2f"),
            "monthly_storage_cost_usd": st.column_config.NumberColumn("Monthly Cost", format="$%.2f"),
            "days_since_modified":      st.column_config.NumberColumn("Days Idle"),
        }
    )
else:
    st.success("✅ No unused tables found")

# ── Storage Growth ─────────────────────────────────────────────
st.subheader("Storage Growth Trend (90 Days)")
storage_df = results.get("storage_growth")
if storage_df is not None and not storage_df.empty:
    fig = px.area(
        storage_df, x="week_start", y="total_storage_gb",
        title="Total Storage (GB) Over Time",
        color_discrete_sequence=["#58A6FF"]
    )
    fig.update_layout(paper_bgcolor="#0D1117", plot_bgcolor="#161B22",
                      font_color="#E6EDF3")
    st.plotly_chart(fig, use_container_width=True)