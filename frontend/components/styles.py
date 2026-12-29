"""Enterprise SaaS CSS styling for the Streamlit Support Operations Console."""

from __future__ import annotations

import streamlit as st


CUSTOM_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .main .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1420px;
    }

    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0f172a 0%, #111c34 100%);
        color: #f8fafc;
        border-right: 1px solid #1e293b;
    }
    section[data-testid="stSidebar"] * {
        color: #e2e8f0;
    }
    section[data-testid="stSidebar"] .stButton button {
        background-color: #1e293b;
        border: 1px solid #334155;
        color: #f8fafc;
    }

    .hero-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 60%, #3730a3 100%);
        color: #ffffff;
        padding: 1.35rem 1.75rem;
        border-radius: 14px;
        margin-bottom: 1.25rem;
        box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }
    .hero-title {
        font-size: 1.45rem;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .hero-subtitle {
        font-size: 0.9rem;
        color: #cbd5e1;
        margin-top: 0.25rem;
    }

    .kpi-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
        margin-bottom: 0.75rem;
    }
    .kpi-label {
        font-size: 0.75rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748b;
    }
    .kpi-value {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0f172a;
        margin-top: 0.2rem;
    }
    .kpi-delta {
        font-size: 0.78rem;
        color: #475569;
        margin-top: 0.15rem;
    }

    .badge {
        display: inline-block;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        margin-right: 0.35rem;
        margin-bottom: 0.2rem;
    }
    .badge-urgent { background: #fee2e2; color: #b91c1c; border: 1px solid #fecaca; }
    .badge-high { background: #ffedd5; color: #c2410c; border: 1px solid #fed7aa; }
    .badge-medium { background: #dbeafe; color: #1d4ed8; border: 1px solid #bfdbfe; }
    .badge-low { background: #f1f5f9; color: #475569; border: 1px solid #e2e8f0; }

    .badge-escalated { background: #fef2f2; color: #991b1b; border: 1px solid #fca5a5; }
    .badge-resolved { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
    .badge-fallback { background: #fef9c3; color: #854d0e; border: 1px solid #fde047; }
    .badge-openai { background: #e0e7ff; color: #3730a3; border: 1px solid #a5b4fc; }
    .badge-demo { background: #f3e8ff; color: #6b21a8; border: 1px solid #d8b4fe; }

    .msg-card {
        border-radius: 10px;
        padding: 0.85rem 1rem;
        margin-bottom: 0.65rem;
        border: 1px solid #e2e8f0;
        font-size: 0.9rem;
        line-height: 1.5;
    }
    .msg-customer { background: #f8fafc; border-left: 4px solid #3b82f6; }
    .msg-ai-draft { background: #fffbeb; border-left: 4px solid #f59e0b; }
    .msg-agent { background: #f0fdf4; border-left: 4px solid #10b981; }
    .msg-internal { background: #f5f3ff; border-left: 4px solid #8b5cf6; }

    .source-card {
        background: #f8fafc;
        border: 1px solid #cbd5e1;
        border-radius: 10px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 0.55rem;
        font-size: 0.84rem;
    }

    .escalation-box {
        background: #fef2f2;
        border: 1px solid #fca5a5;
        border-left: 5px solid #dc2626;
        border-radius: 10px;
        padding: 1rem 1.15rem;
        margin-bottom: 0.85rem;
        font-size: 0.88rem;
    }
</style>
"""


def inject_styles() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_hero(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="hero-header">
            <div class="hero-title">{title}</div>
            <div class="hero-subtitle">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, delta: str = "") -> None:
    delta_html = f'<div class="kpi-delta">{delta}</div>' if delta else ""
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def priority_badge(priority: str) -> str:
    cls = {
        "Urgent": "badge-urgent",
        "High": "badge-high",
        "Medium": "badge-medium",
        "Low": "badge-low",
    }.get(priority, "badge-low")
    return f'<span class="badge {cls}">{priority}</span>'
