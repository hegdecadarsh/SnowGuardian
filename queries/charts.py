"""
components/charts.py
────────────────────────────────────────────────────────────────
Reusable Plotly chart helpers for SnowGuardian Streamlit pages.

Every chart function:
  - Accepts a pandas DataFrame + optional config kwargs
  - Returns a plotly Figure (call st.plotly_chart(fig) in the page)
  - Uses the SnowGuardian dark theme by default
  - Handles empty DataFrames gracefully

Usage:
    from components.charts import bar_warehouse_spend, area_storage_trend
    fig = bar_warehouse_spend(df)
    st.plotly_chart(fig, use_container_width=True)
"""

import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
from typing import Optional

# ── Brand Colors ──────────────────────────────────────────────
COLORS = {
    "blue":       "#58A6FF",
    "green":      "#39D353",
    "red":        "#F85149",
    "amber":      "#D29922",
    "purple":     "#BC8CFF",
    "teal":       "#39C5C8",
    "bg":         "#0D1117",
    "card":       "#161B22",
    "border":     "#21262D",
    "text":       "#E6EDF3",
    "muted":      "#8B949E",
}

# Severity palette used in many charts
SEVERITY_COLORS = [COLORS["green"], COLORS["amber"], COLORS["red"]]


def _base_layout(title: str = "", height: int = 380) -> dict:
    """Base Plotly layout dict — apply to every chart for consistent dark theme."""
    return dict(
        title=dict(
            text=title,
            font=dict(color=COLORS["text"], size=14),
            x=0,
            xanchor="left",
            pad=dict(l=4)
        ),
        height=height,
        paper_bgcolor=COLORS["bg"],
        plot_bgcolor=COLORS["card"],
        font=dict(color=COLORS["text"], family="Inter, sans-serif", size=12),
        margin=dict(l=16, r=16, t=40, b=16),
        showlegend=True,
        legend=dict(
            bgcolor=COLORS["card"],
            bordercolor=COLORS["border"],
            borderwidth=1,
            font=dict(color=COLORS["muted"], size=11),
        ),
        xaxis=dict(
            gridcolor=COLORS["border"],
            linecolor=COLORS["border"],
            tickfont=dict(color=COLORS["muted"], size=11),
            title_font=dict(color=COLORS["muted"]),
        ),
        yaxis=dict(
            gridcolor=COLORS["border"],
            linecolor=COLORS["border"],
            tickfont=dict(color=COLORS["muted"], size=11),
            title_font=dict(color=COLORS["muted"]),
        ),
        hoverlabel=dict(
            bgcolor=COLORS["card"],
            bordercolor=COLORS["border"],
            font=dict(color=COLORS["text"], size=12),
        ),
    )


def _empty_chart(message: str = "No data available", height: int = 200) -> go.Figure:
    """Placeholder chart shown when a DataFrame is empty."""
    fig = go.Figure()
    fig.add_annotation(
        text=f"✅  {message}",
        xref="paper", yref="paper",
        x=0.5, y=0.5,
        showarrow=False,
        font=dict(color=COLORS["muted"], size=14),
    )
    fig.update_layout(**_base_layout(height=height))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


# ══════════════════════════════════════════════════════════════
# COST CHARTS
# ══════════════════════════════════════════════════════════════

def bar_warehouse_spend(
    df: pd.DataFrame,
    x_col: str = "warehouse_name",
    y_col: str = "estimated_cost_usd",
    title: str = "Warehouse Spend — Last 30 Days",
    height: int = 360,
) -> go.Figure:
    """
    Horizontal bar chart of spend per warehouse.
    Color encodes spend magnitude: green → amber → red.
    """
    if df is None or df.empty:
        return _empty_chart("No warehouse spend data found")

    df_sorted = df.sort_values(y_col, ascending=True).tail(15)

    fig = go.Figure(go.Bar(
        x=df_sorted[y_col],
        y=df_sorted[x_col],
        orientation="h",
        marker=dict(
            color=df_sorted[y_col],
            colorscale=[
                [0.0,  COLORS["green"]],
                [0.5,  COLORS["amber"]],
                [1.0,  COLORS["red"]],
            ],
            showscale=False,
            line=dict(width=0),
        ),
        hovertemplate=(
            "<b>%{y}</b><br>"
            "Cost: $%{x:,.2f}<br>"
            "<extra></extra>"
        ),
        text=[f"${v:,.0f}" for v in df_sorted[y_col]],
        textposition="outside",
        textfont=dict(color=COLORS["muted"], size=11),
    ))

    layout = _base_layout(title, height)
    layout["xaxis"]["tickprefix"] = "$"
    layout["xaxis"]["title"] = "Estimated Cost (USD)"
    layout["showlegend"] = False
    fig.update_layout(**layout)
    return fig


def gauge_idle_pct(
    idle_pct: float,
    warehouse_name: str = "",
    height: int = 280,
) -> go.Figure:
    """
    Single gauge showing idle % for a warehouse.
    Green < 30%, Amber 30-50%, Red > 50%.
    """
    color = (
        COLORS["red"]   if idle_pct > 50 else
        COLORS["amber"] if idle_pct > 30 else
        COLORS["green"]
    )

    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=idle_pct,
        number=dict(suffix="%", font=dict(color=color, size=36)),
        delta=dict(reference=30, suffix="%",
                   increasing=dict(color=COLORS["red"]),
                   decreasing=dict(color=COLORS["green"])),
        gauge=dict(
            axis=dict(
                range=[0, 100],
                tickwidth=1,
                tickcolor=COLORS["border"],
                tickfont=dict(color=COLORS["muted"]),
            ),
            bar=dict(color=color, thickness=0.25),
            bgcolor=COLORS["card"],
            borderwidth=1,
            bordercolor=COLORS["border"],
            steps=[
                dict(range=[0,  30],  color=COLORS["bg"]),
                dict(range=[30, 50],  color="#1A1200"),
                dict(range=[50, 100], color="#1A0000"),
            ],
            threshold=dict(
                line=dict(color=COLORS["red"], width=2),
                thickness=0.8,
                value=50
            )
        ),
        title=dict(
            text=f"Idle % — {warehouse_name}" if warehouse_name else "Idle %",
            font=dict(color=COLORS["muted"], size=13)
        ),
    ))

    fig.update_layout(**_base_layout(height=height))
    return fig


def line_daily_spend(
    df: pd.DataFrame,
    date_col: str = "spend_date",
    cost_col: str = "daily_cost_usd",
    spike_df: Optional[pd.DataFrame] = None,
    title: str = "Daily Spend — Last 30 Days",
    height: int = 360,
) -> go.Figure:
    """
    Line chart of daily spend.
    If spike_df is provided, spike days are overlaid as red markers.
    """
    if df is None or df.empty:
        return _empty_chart("No daily spend data found")

    fig = go.Figure()

    # Main spend line
    fig.add_trace(go.Scatter(
        x=df[date_col],
        y=df[cost_col],
        mode="lines+markers",
        name="Daily Spend",
        line=dict(color=COLORS["blue"], width=2),
        marker=dict(size=4, color=COLORS["blue"]),
        hovertemplate="<b>%{x}</b><br>Spend: $%{y:,.2f}<extra></extra>",
        fill="tozeroy",
        fillcolor="rgba(88,166,255,0.08)",
    ))

    # Overlay spike days
    if spike_df is not None and not spike_df.empty:
        fig.add_trace(go.Scatter(
            x=spike_df[date_col],
            y=spike_df[cost_col],
            mode="markers",
            name="Spike Day",
            marker=dict(
                size=10,
                color=COLORS["red"],
                symbol="circle",
                line=dict(color="white", width=1.5),
            ),
            hovertemplate=(
                "<b>SPIKE — %{x}</b><br>"
                "Spend: $%{y:,.2f}<br>"
                "<extra></extra>"
            ),
        ))

    layout = _base_layout(title, height)
    layout["yaxis"]["tickprefix"] = "$"
    layout["xaxis"]["title"] = ""
    layout["yaxis"]["title"] = "Cost (USD)"
    fig.update_layout(**layout)
    return fig


def bar_long_queries(
    df: pd.DataFrame,
    title: str = "Long Running Queries (>5 min)",
    height: int = 340,
) -> go.Figure:
    """
    Horizontal bar of the top long-running queries.
    Colored by duration severity.
    """
    if df is None or df.empty:
        return _empty_chart("No long-running queries found")

    df_top = df.head(15).copy()
    df_top["label"] = (
        df_top["user_name"].fillna("?")
        + " · "
        + df_top["warehouse_name"].fillna("?")
    )

    colors = [
        COLORS["red"]   if d > 30 else
        COLORS["amber"] if d > 10 else
        COLORS["blue"]
        for d in df_top["duration_minutes"]
    ]

    fig = go.Figure(go.Bar(
        x=df_top["duration_minutes"],
        y=df_top["label"],
        orientation="h",
        marker=dict(color=colors, line=dict(width=0)),
        hovertemplate=(
            "<b>%{y}</b><br>"
            "Duration: %{x:.1f} min<br>"
            "<extra></extra>"
        ),
        text=[f"{v:.0f} min" for v in df_top["duration_minutes"]],
        textposition="outside",
        textfont=dict(color=COLORS["muted"], size=11),
    ))

    layout = _base_layout(title, height)
    layout["xaxis"]["title"] = "Duration (minutes)"
    layout["showlegend"] = False
    fig.update_layout(**layout)
    return fig


# ══════════════════════════════════════════════════════════════
# WASTE CHARTS
# ══════════════════════════════════════════════════════════════

def treemap_unused_tables(
    df: pd.DataFrame,
    title: str = "Unused Tables by Storage Size",
    height: int = 420,
) -> go.Figure:
    """
    Treemap of unused tables sized by GB.
    Larger box = more wasted storage.
    """
    if df is None or df.empty:
        return _empty_chart("No unused tables found — great work!")

    fig = px.treemap(
        df,
        path=["table_schema", "table_name"],
        values="size_gb",
        color="days_since_modified",
        color_continuous_scale=[
            [0.0, COLORS["amber"]],
            [1.0, COLORS["red"]],
        ],
        hover_data={"size_gb": ":.2f", "days_since_modified": True},
        title=title,
        height=height,
    )

    fig.update_traces(
        textfont=dict(color=COLORS["text"]),
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Size: %{value:.2f} GB<br>"
            "Days idle: %{color:.0f}<br>"
            "<extra></extra>"
        )
    )
    fig.update_layout(
        paper_bgcolor=COLORS["bg"],
        font=dict(color=COLORS["text"]),
        margin=dict(l=8, r=8, t=40, b=8),
        coloraxis_colorbar=dict(
            title="Days Idle",
            tickfont=dict(color=COLORS["muted"]),
            title_font=dict(color=COLORS["muted"]),
        )
    )
    return fig


def area_storage_growth(
    df: pd.DataFrame,
    date_col: str = "week_start",
    gb_col: str = "total_storage_gb",
    cost_col: str = "weekly_cost_usd",
    title: str = "Storage Growth — Last 90 Days",
    height: int = 360,
) -> go.Figure:
    """
    Dual-axis area chart: storage GB (left) + weekly cost (right).
    """
    if df is None or df.empty:
        return _empty_chart("No storage trend data available")

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    # Storage GB area
    fig.add_trace(
        go.Scatter(
            x=df[date_col],
            y=df[gb_col],
            name="Storage (GB)",
            mode="lines",
            line=dict(color=COLORS["blue"], width=2),
            fill="tozeroy",
            fillcolor="rgba(88,166,255,0.1)",
            hovertemplate="<b>%{x}</b><br>Storage: %{y:.1f} GB<extra></extra>",
        ),
        secondary_y=False,
    )

    # Weekly cost line
    fig.add_trace(
        go.Scatter(
            x=df[date_col],
            y=df[cost_col],
            name="Weekly Cost (USD)",
            mode="lines+markers",
            line=dict(color=COLORS["amber"], width=1.5, dash="dot"),
            marker=dict(size=5, color=COLORS["amber"]),
            hovertemplate="<b>%{x}</b><br>Cost: $%{y:,.2f}<extra></extra>",
        ),
        secondary_y=True,
    )

    layout = _base_layout(title, height)
    fig.update_layout(**layout)
    fig.update_yaxes(
        title_text="Storage (GB)",
        secondary_y=False,
        gridcolor=COLORS["border"],
        tickfont=dict(color=COLORS["muted"]),
    )
    fig.update_yaxes(
        title_text="Weekly Cost (USD)",
        secondary_y=True,
        tickprefix="$",
        gridcolor=COLORS["border"],
        tickfont=dict(color=COLORS["muted"]),
        showgrid=False,
    )
    return fig


def bar_storage_by_database(
    df: pd.DataFrame,
    title: str = "Storage by Database",
    height: int = 320,
) -> go.Figure:
    """
    Stacked/grouped bar showing storage per database.
    """
    if df is None or df.empty:
        return _empty_chart("No database storage data found")

    fig = go.Figure(go.Bar(
        x=df["database_name"],
        y=df["avg_storage_gb"],
        marker=dict(
            color=COLORS["blue"],
            opacity=0.85,
            line=dict(width=0),
        ),
        hovertemplate=(
            "<b>%{x}</b><br>"
            "Avg Storage: %{y:.2f} GB<br>"
            "<extra></extra>"
        ),
        text=[f"{v:.1f} GB" for v in df["avg_storage_gb"]],
        textposition="outside",
        textfont=dict(color=COLORS["muted"], size=10),
    ))

    layout = _base_layout(title, height)
    layout["yaxis"]["title"] = "Storage (GB)"
    layout["showlegend"] = False
    fig.update_layout(**layout)
    return fig


# ══════════════════════════════════════════════════════════════
# GOVERNANCE CHARTS
# ══════════════════════════════════════════════════════════════

def donut_risk_breakdown(
    counts: dict,
    title: str = "Governance Risk Breakdown",
    height: int = 320,
) -> go.Figure:
    """
    Donut chart showing count of findings per risk level.
    counts = {"CRITICAL": 2, "HIGH": 5, "MEDIUM": 8, "OK": 30}
    """
    labels = list(counts.keys())
    values = list(counts.values())

    color_map = {
        "CRITICAL": COLORS["red"],
        "HIGH":     COLORS["red"],
        "MEDIUM":   COLORS["amber"],
        "LOW":      COLORS["blue"],
        "OK":       COLORS["green"],
    }
    colors = [color_map.get(l, COLORS["muted"]) for l in labels]

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.55,
        marker=dict(colors=colors, line=dict(color=COLORS["bg"], width=2)),
        textfont=dict(color=COLORS["text"], size=12),
        hovertemplate="<b>%{label}</b><br>Count: %{value}<br><extra></extra>",
    ))

    total = sum(values)
    fig.add_annotation(
        text=f"<b>{total}</b><br><span style='font-size:10px'>findings</span>",
        x=0.5, y=0.5,
        showarrow=False,
        font=dict(color=COLORS["text"], size=18),
    )

    layout = _base_layout(title, height)
    layout["showlegend"] = True
    fig.update_layout(**layout)
    return fig


def heatmap_privilege_matrix(
    df: pd.DataFrame,
    title: str = "Privilege Grant Heatmap (User × Object Type)",
    height: int = 380,
) -> go.Figure:
    """
    Heatmap showing which users have grants on which object types.
    df must have columns: username, object_type, count.
    Brighter = more grants = more risk.
    """
    if df is None or df.empty:
        return _empty_chart("No direct privilege grants found — great work!")

    if "granted_on" in df.columns and "username" in df.columns:
        pivot = (
            df.groupby(["username", "granted_on"])
              .size()
              .reset_index(name="count")
              .pivot(index="username", columns="granted_on", values="count")
              .fillna(0)
        )
    else:
        return _empty_chart("Unexpected data shape for privilege matrix")

    fig = go.Figure(go.Heatmap(
        z=pivot.values,
        x=pivot.columns.tolist(),
        y=pivot.index.tolist(),
        colorscale=[
            [0.0, COLORS["card"]],
            [0.4, COLORS["amber"]],
            [1.0, COLORS["red"]],
        ],
        hovertemplate=(
            "User: <b>%{y}</b><br>"
            "Object Type: <b>%{x}</b><br>"
            "Grants: %{z}<br>"
            "<extra></extra>"
        ),
        showscale=True,
        colorbar=dict(
            tickfont=dict(color=COLORS["muted"]),
            title=dict(text="# Grants", font=dict(color=COLORS["muted"])),
        ),
    ))

    layout = _base_layout(title, height)
    layout["xaxis"]["title"] = "Object Type"
    layout["yaxis"]["title"] = "User"
    fig.update_layout(**layout)
    return fig


def bar_stale_users(
    df: pd.DataFrame,
    title: str = "Stale Users by Days Since Last Login",
    height: int = 320,
) -> go.Figure:
    """
    Bar chart showing users ordered by days since last login.
    Color encodes risk: amber (90d+), red (180d+ / never).
    """
    if df is None or df.empty:
        return _empty_chart("No stale users found")

    df_sorted = df.sort_values("days_since_login", ascending=False).head(20)

    bar_colors = [
        COLORS["red"]   if d > 180 else COLORS["amber"]
        for d in df_sorted["days_since_login"].fillna(9999)
    ]

    fig = go.Figure(go.Bar(
        x=df_sorted["username"],
        y=df_sorted["days_since_login"].fillna(9999),
        marker=dict(color=bar_colors, line=dict(width=0)),
        hovertemplate=(
            "<b>%{x}</b><br>"
            "Days since login: %{y}<br>"
            "<extra></extra>"
        ),
    ))

    layout = _base_layout(title, height)
    layout["yaxis"]["title"] = "Days Since Login"
    layout["showlegend"] = False
    layout["xaxis"]["tickangle"] = -35
    fig.update_layout(**layout)
    return fig


# ══════════════════════════════════════════════════════════════
# SCORE / OVERVIEW CHARTS
# ══════════════════════════════════════════════════════════════

def line_score_trend(
    history: list[dict],
    title: str = "SnowGuardian Score — 90 Day Trend",
    height: int = 300,
) -> go.Figure:
    """
    Multi-line chart showing overall + sub-scores over time.
    history = list of dicts with keys: date, overall, cost, waste, governance
    """
    if not history:
        return _empty_chart("No historical score data yet — check back tomorrow")

    df = pd.DataFrame(history)

    fig = go.Figure()

    traces = [
        ("overall",    "Overall Score",     COLORS["blue"],   3),
        ("cost",       "Cost Health",       COLORS["red"],    1.5),
        ("waste",      "Waste Health",      COLORS["amber"],  1.5),
        ("governance", "Governance Health", COLORS["purple"], 1.5),
    ]

    for col, name, color, width in traces:
        if col not in df.columns:
            continue
        fig.add_trace(go.Scatter(
            x=df["date"],
            y=df[col],
            name=name,
            mode="lines+markers",
            line=dict(color=color, width=width),
            marker=dict(size=4 if width == 1.5 else 6, color=color),
            hovertemplate=f"<b>{name}</b><br>%{{x}}<br>Score: %{{y}}<extra></extra>",
        ))

    # Reference band: good zone (70-100)
    fig.add_hrect(
        y0=70, y1=100,
        fillcolor="rgba(57,211,83,0.04)",
        line_width=0,
        annotation_text="Healthy zone",
        annotation_font=dict(color=COLORS["green"], size=10),
        annotation_position="top left",
    )

    layout = _base_layout(title, height)
    layout["yaxis"]["range"] = [0, 105]
    layout["yaxis"]["title"] = "Score"
    fig.update_layout(**layout)
    return fig


def scorecard_row(scores: dict) -> None:
    """
    Renders a row of st.metric cards for the 4 main scores.
    scores = {"overall": 47, "cost": 38, "waste": 52, "governance": 61}

    Call directly from a Streamlit page — does not return a Figure.
    Import streamlit inside to keep charts.py independent of st for testing.
    """
    import streamlit as st

    def _delta(s):
        if s >= 70: return "Healthy"
        if s >= 45: return "Needs Attention"
        return "Critical"

    cols = st.columns(4)
    labels = [
        ("❄️ Overall",       "overall"),
        ("💸 Cost Health",   "cost"),
        ("🗄 Waste Health",  "waste"),
        ("🔒 Governance",    "governance"),
    ]

    for col, (label, key) in zip(cols, labels):
        val = scores.get(key, 0)
        col.metric(label=label, value=f"{val}/100", delta=_delta(val))
