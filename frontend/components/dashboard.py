"""Executive Support Operations Dashboard backed by live FastAPI & DB aggregations."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from frontend.components.styles import render_hero, render_kpi_card
from frontend.utils.api_client import ApiClientError, SupportApiClient


def render_dashboard(client: SupportApiClient) -> None:
    render_hero(
        "Support Operations Command Center",
        "Real-time ticket volume, AI confidence calibration, sentiment health, and escalation monitoring.",
    )

    col_f1, col_f2, col_f3, col_f4 = st.columns([1.2, 1.2, 2.0, 0.8])
    default_start = date.today() - timedelta(days=30)
    with col_f1:
        date_from = st.date_input("From Date", value=default_start, key="dash_from")
    with col_f2:
        date_to = st.date_input("To Date", value=date.today(), key="dash_to")
    with col_f3:
        quick_search = st.text_input("Quick Search Tickets", placeholder="Ticket #, subject, customer email...")
    with col_f4:
        st.write("")
        st.write("")
        if st.button("Refresh", use_container_width=True):
            st.rerun()

    try:
        overview = client.analytics_overview(str(date_from), str(date_to))
        ticket_stats = client.analytics_tickets(str(date_from), str(date_to))
        escalations = client.analytics_escalations(str(date_from), str(date_to))
    except ApiClientError as exc:
        st.error(f"Failed to load dashboard data: {exc.message}")
        return

    # Operational notifications strip
    if overview.get("ai_mode") == "fallback":
        st.info(
            "Running in **Deterministic Offline Fallback Mode** (no live OpenAI API key detected). "
            "All ticket triage, ChromaDB retrieval, confidence scoring, and escalation rules remain active."
        )
    if escalations.get("prompt_injection_flagged_count", 0) > 0 or overview.get("escalated_tickets", 0) > 0:
        n_col1, n_col2 = st.columns(2)
        with n_col1:
            if overview.get("escalated_tickets", 0) > 0:
                st.warning(
                    f"**Operational Alert:** {overview['escalated_tickets']} ticket(s) currently require human escalation review."
                )
        with n_col2:
            if escalations.get("prompt_injection_flagged_count", 0) > 0:
                st.error(
                    f"**Security Notice:** {escalations['prompt_injection_flagged_count']} ticket(s) flagged for potential prompt-injection attempts."
                )

    # Row 1 KPIs
    r1 = st.columns(5)
    with r1[0]:
        render_kpi_card("Total Tickets", f"{overview['total_tickets']}", "Selected date range")
    with r1[1]:
        render_kpi_card("Open Tickets", f"{overview['open_tickets']}", f"{overview['in_progress_tickets']} in progress")
    with r1[2]:
        render_kpi_card("Pending Customer", f"{overview['pending_tickets']}", "Waiting for reply")
    with r1[3]:
        render_kpi_card(
            "Resolved & Closed",
            f"{overview['resolved_tickets'] + overview['closed_tickets']}",
            f"Resolution rate: {overview['resolution_rate']:.1f}%",
        )
    with r1[4]:
        render_kpi_card(
            "Escalated Tickets",
            f"{overview['escalated_tickets']}",
            f"Escalation rate: {overview['escalation_rate']:.1f}%",
        )

    # Row 2 KPIs
    r2 = st.columns(5)
    with r2[0]:
        render_kpi_card("Avg AI Confidence", f"{overview['avg_ai_confidence']:.2f}", "Evidence-calibrated")
    with r2[1]:
        avg_res = overview.get("avg_resolution_time_minutes")
        res_str = f"{avg_res:.0f} min" if avg_res is not None else "N/A"
        render_kpi_card("Avg Resolution Time", res_str, "Across resolved tickets")
    with r2[2]:
        render_kpi_card("Resolution Rate", f"{overview['resolution_rate']:.1f}%", "Resolved + Closed")
    with r2[3]:
        render_kpi_card("Escalation Rate", f"{overview['escalation_rate']:.1f}%", "Human handoff share")
    with r2[4]:
        render_kpi_card(
            "Knowledge Base",
            f"{overview['total_documents']} docs",
            f"{overview['total_chunks']} ChromaDB chunks",
        )

    # Ticket Volume Trend + Priority Distribution
    c_left, c_right = st.columns([1.65, 1.0])
    with c_left:
        st.subheader("Ticket Volume Trend")
        vol = ticket_stats.get("volume_over_time", [])
        if vol:
            df_vol = pd.DataFrame(vol)
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(x=df_vol["date"], y=df_vol["total"], mode="lines+markers", name="Total", line=dict(color="#2563eb", width=2.5))
            )
            fig.add_trace(
                go.Scatter(x=df_vol["date"], y=df_vol["resolved"], mode="lines+markers", name="Resolved", line=dict(color="#16a34a", width=2))
            )
            fig.add_trace(
                go.Scatter(x=df_vol["date"], y=df_vol["escalated"], mode="lines+markers", name="Escalated", line=dict(color="#dc2626", width=2))
            )
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=10), legend=dict(orientation="h", y=1.12))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.caption("No ticket volume data in selected window.")

    with c_right:
        st.subheader("Priority Distribution")
        prio = overview.get("priority_distribution", [])
        if prio:
            df_p = pd.DataFrame(prio)
            color_map = {"Urgent": "#dc2626", "High": "#ea580c", "Medium": "#2563eb", "Low": "#64748b"}
            fig_p = px.pie(
                df_p,
                values="count",
                names="label",
                hole=0.52,
                color="label",
                color_discrete_map=color_map,
            )
            fig_p.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=10))
            st.plotly_chart(fig_p, use_container_width=True)

    # Category Distribution + Sentiment Distribution
    c2_left, c2_right = st.columns([1.3, 1.0])
    with c2_left:
        st.subheader("Category Distribution")
        cats = overview.get("category_distribution", [])
        if cats:
            df_c = pd.DataFrame(cats).sort_values("count")
            fig_c = px.bar(
                df_c,
                x="count",
                y="label",
                orientation="h",
                color="count",
                color_continuous_scale="Blues",
                text="count",
            )
            fig_c.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), coloraxis_showscale=False, yaxis_title="")
            st.plotly_chart(fig_c, use_container_width=True)

    with c2_right:
        st.subheader("Customer Sentiment")
        sents = overview.get("sentiment_distribution", [])
        if sents:
            df_s = pd.DataFrame(sents)
            s_colors = {"Positive": "#16a34a", "Neutral": "#64748b", "Negative": "#dc2626"}
            fig_s = px.bar(df_s, x="label", y="count", color="label", color_discrete_map=s_colors, text="percentage")
            fig_s.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig_s.update_layout(height=300, margin=dict(l=10, r=10, t=15, b=10), showlegend=False, xaxis_title="")
            st.plotly_chart(fig_s, use_container_width=True)

    # Recent Tickets Table (searchable)
    st.subheader("Recent Support Tickets" + (f" matching '{quick_search}'" if quick_search else ""))
    try:
        listing = client.list_tickets({"page": 1, "page_size": 12, "search": quick_search})
        items = listing.get("items", [])
        if items:
            df_t = pd.DataFrame(items)[
                [
                    "ticket_number",
                    "subject",
                    "customer_name",
                    "category",
                    "priority",
                    "sentiment",
                    "status",
                    "ai_confidence",
                    "is_escalated",
                    "is_demo",
                ]
            ]
            st.dataframe(df_t, use_container_width=True, hide_index=True)
        else:
            st.caption("No tickets matched your filter.")
    except ApiClientError as exc:
        st.warning(exc.message)
