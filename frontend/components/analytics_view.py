"""Deep Operations Analytics, Agent Performance, Audit Logs, and CSV Export view."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.components.styles import render_hero
from frontend.utils.api_client import ApiClientError, SupportApiClient


def render_analytics_view(client: SupportApiClient) -> None:
    render_hero(
        "Operations Analytics & Reporting",
        "Database-aggregated metrics for AI confidence calibration, escalation root causes, sentiment breakdown, and agent throughput.",
    )

    f1, f2, f3 = st.columns([1.2, 1.2, 1.2])
    with f1:
        date_from = st.date_input("Start Date", value=date.today() - timedelta(days=30), key="an_from")
    with f2:
        date_to = st.date_input("End Date", value=date.today(), key="an_to")
    with f3:
        st.write("")
        st.write("")
        try:
            csv_bytes = client.export_tickets_csv()
            st.download_button(
                "Export Tickets CSV",
                data=csv_bytes,
                file_name="support_tickets_report.csv",
                mime="text/csv",
                use_container_width=True,
            )
        except ApiClientError:
            st.caption("CSV export unavailable")

    try:
        t_stats = client.analytics_tickets(str(date_from), str(date_to))
        e_stats = client.analytics_escalations(str(date_from), str(date_to))
        s_stats = client.analytics_sentiment(str(date_from), str(date_to))
        logs = client.audit_logs(limit=100)
    except ApiClientError as exc:
        st.error(exc.message)
        return

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("AI Confidence Distribution")
        ch = t_stats.get("confidence_histogram", [])
        if ch:
            df_h = pd.DataFrame(ch)
            fig_h = px.bar(df_h, x="label", y="count", text="count", color_discrete_sequence=["#4f46e5"])
            fig_h.update_layout(height=300, xaxis_title="Confidence Band", yaxis_title="Tickets", margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig_h, use_container_width=True)

    with c2:
        st.subheader("Escalation Triggers")
        er = e_stats.get("by_reason", [])
        if er:
            df_e = pd.DataFrame(er).sort_values("count")
            fig_e = px.bar(df_e, x="count", y="label", orientation="h", text="count", color_discrete_sequence=["#dc2626"])
            fig_e.update_layout(height=300, yaxis_title="", margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig_e, use_container_width=True)
        else:
            st.caption("No escalations in selected period.")

    c3, c4 = st.columns(2)
    with c3:
        st.subheader("Sentiment by Category")
        rows = []
        for cat, items in s_stats.get("by_category", {}).items():
            for it in items:
                rows.append({"Category": cat, "Sentiment": it["label"], "Count": it["count"]})
        if rows:
            df_sc = pd.DataFrame(rows)
            fig_sc = px.bar(
                df_sc,
                x="Category",
                y="Count",
                color="Sentiment",
                barmode="stack",
                color_discrete_map={"Positive": "#16a34a", "Neutral": "#64748b", "Negative": "#dc2626"},
            )
            fig_sc.update_layout(height=300, margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig_sc, use_container_width=True)

    with c4:
        st.subheader("AI Mode Usage")
        modes = t_stats.get("ai_mode_breakdown", [])
        if modes:
            df_m = pd.DataFrame(modes)
            fig_m = px.pie(df_m, values="count", names="label", hole=0.5)
            fig_m.update_layout(height=300, margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig_m, use_container_width=True)

    st.subheader("Agent Performance")
    ap = t_stats.get("agent_performance", [])
    if ap:
        st.dataframe(pd.DataFrame(ap), use_container_width=True, hide_index=True)

    st.subheader("Frequently Reported Issues")
    issues = t_stats.get("frequently_reported_issues", [])
    if issues:
        st.dataframe(pd.DataFrame(issues), use_container_width=True, hide_index=True)

    with st.expander("Recent System Audit Log (100 events)", expanded=False):
        if logs:
            st.dataframe(
                [
                    {
                        "Timestamp": l["created_at"][:19].replace("T", " "),
                        "Entity": f"{l['entity_type']}:{l['entity_id']}",
                        "Action": l["action"],
                        "Actor": l.get("actor_email") or l["actor_type"],
                        "Details": str(l.get("details", {})),
                    }
                    for l in logs
                ],
                use_container_width=True,
                hide_index=True,
            )
