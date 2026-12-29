"""Streamlit session state initialization and helpers."""

from __future__ import annotations

import os
import streamlit as st


DEFAULT_API_URL = os.getenv("BACKEND_API_URL", "http://127.0.0.1:8000").rstrip("/")


def init_session_state() -> None:
    defaults = {
        "api_url": DEFAULT_API_URL,
        "auth_token": None,
        "current_agent": None,
        "selected_ticket_id": None,
        "active_page": "Operations Dashboard",
        "draft_editor_cache": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def is_authenticated() -> bool:
    return bool(st.session_state.get("auth_token") and st.session_state.get("current_agent"))


def set_auth(token: str, agent: dict) -> None:
    st.session_state["auth_token"] = token
    st.session_state["current_agent"] = agent


def clear_auth() -> None:
    st.session_state["auth_token"] = None
    st.session_state["current_agent"] = None
    st.session_state["selected_ticket_id"] = None
