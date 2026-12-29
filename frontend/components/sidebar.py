"""Sidebar navigation, authentication status, and live backend health indicators."""

from __future__ import annotations

import streamlit as st

from frontend.utils.api_client import ApiClientError, SupportApiClient
from frontend.utils.state import clear_auth, is_authenticated

PAGES = [
    "Operations Dashboard",
    "Agent Review Workspace",
    "Submit Support Ticket",
    "Knowledge Base Portal",
    "Analytics & Reports",
]


def render_sidebar(client: SupportApiClient) -> str:
    with st.sidebar:
        st.markdown("### SupportAI Enterprise")
        st.caption("Intelligent Support Automation")

        # Live backend health badge
        try:
            health = client.health()
            ai_mode = health.get("ai_mode", "fallback")
            mode_label = "OpenAI gpt-4o-mini" if ai_mode == "openai" else "Offline Fallback"
            emb_label = "text-embedding-3-small" if health.get("embedding_mode") == "openai" else "Local Deterministic"
            st.markdown(
                f"""
                <div style="background:#1e293b;padding:0.65rem 0.8rem;border-radius:8px;font-size:0.78rem;margin-bottom:0.8rem;border:1px solid #334155;">
                    <div><b>API:</b> Online ({health.get('database_dialect', 'db').upper()})</div>
                    <div><b>AI Mode:</b> {mode_label}</div>
                    <div><b>Embeddings:</b> {emb_label}</div>
                    <div><b>Chunks Indexed:</b> {health.get('vector_chunks_indexed', 0)}</div>
                    <div><b>Escalation Cutoff:</b> {health.get('escalation_confidence_threshold', 0.70):.2f}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        except ApiClientError:
            st.error("Backend API unreachable")

        st.divider()

        current = st.session_state.get("active_page", PAGES[0])
        if current not in PAGES:
            current = PAGES[0]
        selected = st.radio(
            "Navigation",
            PAGES,
            index=PAGES.index(current),
            label_visibility="collapsed",
        )
        st.session_state["active_page"] = selected

        st.divider()
        if is_authenticated():
            agent = st.session_state["current_agent"]
            st.markdown(f"**{agent['name']}**")
            st.caption(f"{agent['role'].upper()} · {agent['department']}")
            if st.button("Sign Out", use_container_width=True):
                clear_auth()
                st.rerun()
        else:
            st.caption("Sign in for staff console access.")

        st.divider()
        st.caption(f"API Target: `{client.base_url}`")
    return selected
