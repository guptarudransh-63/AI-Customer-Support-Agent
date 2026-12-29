"""Main entry point for the AI Customer Support Agent Streamlit console."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from frontend.components.analytics_view import render_analytics_view
from frontend.components.dashboard import render_dashboard
from frontend.components.intake_form import render_intake_form
from frontend.components.knowledge_base import render_knowledge_base
from frontend.components.sidebar import render_sidebar
from frontend.components.styles import inject_styles, render_hero
from frontend.components.ticket_workspace import render_ticket_workspace
from frontend.utils.api_client import ApiClientError, SupportApiClient
from frontend.utils.state import init_session_state, is_authenticated, set_auth

st.set_page_config(
    page_title="AI Customer Support Agent — Enterprise Console",
    page_icon="🎧",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _render_login(client: SupportApiClient) -> None:
    render_hero(
        "AI Customer Support Agent — Enterprise Platform",
        "Secure staff sign-in for the operations dashboard, human-in-the-loop review queue, RAG knowledge portal, and analytics.",
    )
    col_l, col_r = st.columns([1.2, 1.0], gap="large")
    with col_l:
        with st.form("staff_login_form"):
            email = st.text_input("Staff Email", value="admin@supportai.example")
            password = st.text_input("Password", type="password", value="")
            submit = st.form_submit_button("Sign In", type="primary", use_container_width=True)
        if submit:
            try:
                resp = client.login(email.strip(), password)
                set_auth(resp["access_token"], resp["agent"])
                st.rerun()
            except ApiClientError as exc:
                st.error(f"Sign-in failed: {exc.message}")
    with col_r:
        st.info(
            "**Default Demo Accounts** (configured in `.env.example`):\n\n"
            "- **Admin:** `admin@supportai.example` / `ChangeMeAdmin!2026`\n"
            "- **Agent:** `agent@supportai.example` / `ChangeMeAgent!2026`\n"
            "- **Lead:** `lead@supportai.example` / `ChangeMeAgent!2026`\n\n"
            "You can also switch to **Submit Support Ticket** in the sidebar without signing in."
        )


def main() -> None:
    init_session_state()
    inject_styles()

    client = SupportApiClient(
        base_url=st.session_state["api_url"],
        token=st.session_state.get("auth_token"),
    )
    page = render_sidebar(client)

    # Public customer ticket intake works without staff sign-in
    if page == "Submit Support Ticket":
        render_intake_form(client)
        return

    if not is_authenticated():
        _render_login(client)
        return

    if page == "Operations Dashboard":
        render_dashboard(client)
    elif page == "Agent Review Workspace":
        render_ticket_workspace(client)
    elif page == "Knowledge Base Portal":
        render_knowledge_base(client)
    elif page == "Analytics & Reports":
        render_analytics_view(client)


if __name__ == "__main__":
    main()
