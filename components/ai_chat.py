"""
components/ai_chat.py
Renders the AI chat interface and query optimizer in Streamlit.
Drop into any page with: from components.ai_chat import render_chat
"""

import streamlit as st
from services.ai_advisor import chat, optimize_query, generate_fix_script, explain_score
from services.scorer import ScoreResult


def render_score_explanation(score: ScoreResult, account: str):
    """
    Auto-generated AI explanation shown right below the score gauge.
    Cached per session so it doesn't re-call the API on every rerun.
    """
    if "ai_explanation" not in st.session_state:
        with st.spinner("AI analyzing your results..."):
            st.session_state["ai_explanation"] = explain_score(score, account)

    st.info(f"🤖 **AI Summary**\n\n{st.session_state['ai_explanation']}")


def render_chat(score: ScoreResult, account: str):
    """
    Full multi-turn chat interface. Call from any page.
    Maintains conversation history in st.session_state.
    """
    st.subheader("🤖 Ask SnowGuardian AI")
    st.caption(
        "Ask anything about your findings — "
        "\"Which warehouse should I suspend first?\", "
        "\"Explain my governance score\", "
        "\"What's causing my cost spikes?\""
    )

    # Initialize chat history
    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = []

    # Render existing messages
    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # Suggested starter questions (shown only before first message)
    if not st.session_state["chat_history"]:
        st.markdown("**Try asking:**")
        cols = st.columns(3)
        starters = [
            "Why is my cost score low?",
            "What should I fix first?",
            "Explain my governance risks",
        ]
        for col, question in zip(cols, starters):
            if col.button(question, use_container_width=True):
                _process_message(question, score, account)
                st.rerun()

    # Chat input
    if user_input := st.chat_input("Ask about your Snowflake account..."):
        _process_message(user_input, score, account)
        st.rerun()

    # Clear history button
    if st.session_state["chat_history"]:
        if st.button("🗑 Clear conversation", type="secondary"):
            st.session_state["chat_history"] = []
            st.rerun()


def render_query_optimizer(score: ScoreResult, account: str):
    """
    Query optimization panel — paste a slow query, get it rewritten.
    """
    st.subheader("⚡ Query Optimizer")
    st.caption("Paste a slow query and AI will rewrite it with Snowflake best practices.")

    slow_query = st.text_area(
        "Paste your slow query here",
        height=200,
        placeholder="""SELECT *
FROM huge_table t
JOIN another_table a ON t.id = a.id
WHERE YEAR(t.created_at) = 2024""",
    )

    if st.button("🔍 Optimize Query", type="primary", disabled=not slow_query.strip()):
        with st.spinner("AI analyzing query..."):
            result = optimize_query(slow_query, score, account)

        col1, col2 = st.columns([1, 1])

        with col1:
            st.markdown("**🔎 Root Cause**")
            st.info(result["analysis"])
            st.markdown("**📈 Expected Improvement**")
            st.success(result["expected_improvement"])

        with col2:
            st.markdown("**✅ Optimized Query**")
            st.code(result["rewritten_sql"], language="sql")


def render_fix_script(score: ScoreResult, account: str):
    """
    One-click generate a complete SQL fix script for all RED findings.
    """
    red_count = sum(1 for f in score.findings if f.severity == "RED")

    if red_count == 0:
        st.success("✅ No critical findings — nothing urgent to fix.")
        return

    st.subheader("🔧 Auto-Generated Fix Script")
    st.caption(
        f"AI will generate production-ready SQL to fix all {red_count} critical findings. "
        f"Review before running — always test in a non-production environment first."
    )

    if st.button(
        f"⚡ Generate Fix Script ({red_count} critical findings)",
        type="primary"
    ):
        with st.spinner("Generating fix script..."):
            script = generate_fix_script(score, account)

        st.code(script, language="sql")

        st.download_button(
            label="⬇️ Download Fix Script",
            data=script,
            file_name=f"snowguardian_fixes_{account}.sql",
            mime="text/plain",
        )


# ── Private helpers ───────────────────────────────────────────

def _process_message(user_input: str, score: ScoreResult, account: str):
    """Add user message, call API, add assistant response to history."""
    history = st.session_state.get("chat_history", [])

    # Show user message immediately
    with st.chat_message("user"):
        st.markdown(user_input)

    history.append({"role": "user", "content": user_input})

    # Get AI response
    with st.chat_message("assistant"):
        with st.spinner(""):
            response = chat(user_input, score, account, history)
        st.markdown(response)

    history.append({"role": "assistant", "content": response})
    st.session_state["chat_history"] = history