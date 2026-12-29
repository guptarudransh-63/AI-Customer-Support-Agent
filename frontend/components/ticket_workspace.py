"""Human-in-the-loop Agent Review Workspace for triaging, editing, approving, and resolving tickets."""

from __future__ import annotations

import html
import streamlit as st

from frontend.components.styles import priority_badge, render_hero
from frontend.utils.api_client import ApiClientError, SupportApiClient

STATUS_OPTIONS = ["New", "Open", "In Progress", "Waiting for Customer", "Escalated", "Resolved", "Closed"]
PRIORITY_OPTIONS = ["All", "Urgent", "High", "Medium", "Low"]
CATEGORY_OPTIONS = ["All", "Billing", "Technical Support", "Account Access", "Product Inquiry", "Bug Report", "General"]


def _escape(text: str) -> str:
    return html.escape(text or "").replace("\n", "<br>")


def render_ticket_workspace(client: SupportApiClient) -> None:
    render_hero(
        "Human-in-the-Loop Agent Workspace",
        "Inspect AI diagnoses, verify retrieved ChromaDB sources, review escalation summaries, and approve customer replies.",
    )

    # Queue filters
    f1, f2, f3, f4, f5 = st.columns([1.8, 1.0, 1.2, 1.1, 0.9])
    with f1:
        search = st.text_input("Search", placeholder="Ticket #, subject, name, email...", key="ws_search")
    with f2:
        prio = st.selectbox("Priority", PRIORITY_OPTIONS, key="ws_prio")
    with f3:
        cat = st.selectbox("Category", CATEGORY_OPTIONS, key="ws_cat")
    with f4:
        status_f = st.selectbox("Status", ["All", *STATUS_OPTIONS], key="ws_status")
    with f5:
        esc_only = st.checkbox("Escalated only", key="ws_esc")

    try:
        listing = client.list_tickets(
            {
                "page": 1,
                "page_size": 100,
                "search": search,
                "priority": prio,
                "category": cat,
                "status": status_f,
                "escalated": True if esc_only else None,
            }
        )
        agents = client.list_agents()
    except ApiClientError as exc:
        st.error(f"Error loading tickets: {exc.message}")
        return

    tickets = listing.get("items", [])
    if not tickets:
        st.info("No tickets match the current filters.")
        return

    left_col, right_col = st.columns([1.0, 2.1], gap="large")

    # Ticket Queue List
    with left_col:
        st.markdown(f"**Queue ({listing.get('total', len(tickets))} tickets)**")
        selected_id = st.session_state.get("selected_ticket_id")
        if selected_id not in {t["id"] for t in tickets}:
            selected_id = tickets[0]["id"]
            st.session_state["selected_ticket_id"] = selected_id

        with st.container(height=680):
            for t in tickets:
                label = (
                    f"{'🚨 ' if t['is_escalated'] else ''}{t['ticket_number']} · "
                    f"[{t['priority']}] {t['subject'][:44]}"
                )
                btn_type = "primary" if t["id"] == selected_id else "secondary"
                if st.button(label, key=f"sel_t_{t['id']}", use_container_width=True, type=btn_type):
                    st.session_state["selected_ticket_id"] = t["id"]
                    st.rerun()
                st.caption(
                    f"{t['category']} · {t['status']} · Conf: {t['ai_confidence']:.2f} · "
                    f"{t['customer_name']}" + (" · DEMO" if t.get("is_demo") else "")
                )

    # Ticket Detail & Human Approval Console
    with right_col:
        try:
            detail = client.get_ticket(selected_id)
        except ApiClientError as exc:
            st.error(exc.message)
            return

        mode_cls = "badge-openai" if detail["ai_mode"] == "openai" else "badge-fallback"
        esc_badge = '<span class="badge badge-escalated">ESCALATED</span>' if detail["is_escalated"] else ""
        demo_badge = '<span class="badge badge-demo">DEMO DATA</span>' if detail.get("is_demo") else ""
        inj_badge = '<span class="badge badge-urgent">PROMPT INJECTION FLAGGED</span>' if detail.get("prompt_injection_flagged") else ""

        st.markdown(
            f"### {detail['ticket_number']}: {detail['subject']}\n"
            f"{priority_badge(detail['priority'])}"
            f'<span class="badge badge-medium">{detail["status"]}</span>'
            f'<span class="badge badge-low">{detail["category"]}</span>'
            f'<span class="badge badge-low">{detail["sentiment"]}</span>'
            f'<span class="badge {mode_cls}">AI: {detail["ai_mode"].upper()}</span>'
            f"{esc_badge}{inj_badge}{demo_badge}",
            unsafe_allow_html=True,
        )
        cust = detail["customer"]
        st.caption(
            f"Customer: **{cust['name']}** ({cust['email']}) · Tier: `{cust['tier']}` · "
            f"Department: `{detail['department']}`"
        )

        # Escalation handoff banner
        if detail["is_escalated"] and detail.get("escalation_summary"):
            es = detail["escalation_summary"]
            rules_str = ", ".join(es.get("triggered_rules") or [])
            st.markdown(
                f"""
                <div class="escalation-box">
                    <b>🚨 Escalation Handoff Summary</b><br>
                    <b>Reason:</b> {_escape(es.get('escalation_reason') or detail.get('escalation_reason') or '')}<br>
                    <b>Triggered Rules:</b> <code>{html.escape(rules_str)}</code><br>
                    <b>Recommended Human Action:</b> {_escape(es.get('recommended_human_action') or '')}<br>
                    <b>Missing Info:</b> {_escape('; '.join(es.get('missing_information') or []))}
                </div>
                """,
                unsafe_allow_html=True,
            )

        tabs = st.tabs(["Conversation & Approval", "AI Diagnosis & Sources", "Lifecycle & Notes", "Audit History"])

        # --- TAB 1: Conversation & Human-in-the-loop Draft Approval ---
        with tabs[0]:
            latest_draft = None
            for msg in detail.get("messages", []):
                st_type = msg["sender_type"]
                css_cls = {
                    "customer": "msg-customer",
                    "ai_draft": "msg-ai-draft",
                    "agent": "msg-agent",
                    "internal_note": "msg-internal",
                }.get(st_type, "msg-customer")

                tag = st_type.replace("_", " ").upper()
                if st_type == "ai_draft":
                    tag = f"AI DRAFT ({msg['approval_status'].upper()})"
                    if msg["approval_status"] == "draft":
                        latest_draft = msg
                elif st_type == "internal_note":
                    tag = "INTERNAL NOTE (PRIVATE)"

                st.markdown(
                    f"""
                    <div class="msg-card {css_cls}">
                        <div style="font-size:0.74rem;font-weight:600;color:#475569;margin-bottom:0.3rem;">
                            {tag} · {html.escape(msg['sender_name'])} · {msg['created_at'][:19].replace('T', ' ')} UTC
                        </div>
                        <div>{_escape(msg['content'])}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            st.divider()
            st.markdown("#### Draft Review & Human Approval")
            if latest_draft:
                st.caption("AI-generated drafts are NEVER sent automatically. Edit as needed, then approve & send.")
                snap = latest_draft.get("confidence_snapshot") or {}
                if snap.get("disclaimer"):
                    st.warning(snap["disclaimer"])
                default_text = latest_draft["content"]
            else:
                default_text = ""

            edited_reply = st.text_area(
                "Response Composer (edit AI draft or write custom reply)",
                value=default_text,
                height=190,
                key=f"reply_box_{detail['id']}_{latest_draft['id'] if latest_draft else 'new'}",
            )
            guidance = st.text_input(
                "Optional guidance for AI draft regeneration",
                placeholder="e.g., Emphasize 14-day annual refund policy and ask for invoice ID...",
                key=f"guide_{detail['id']}",
            )

            b1, b2, b3 = st.columns([1.3, 1.2, 1.1])
            with b1:
                approve_label = "Approve & Send Draft" if latest_draft else "Send Agent Reply"
                if st.button(approve_label, type="primary", use_container_width=True, disabled=not edited_reply.strip()):
                    try:
                        client.add_message(
                            detail["id"],
                            {
                                "content": edited_reply.strip(),
                                "sender_type": "agent",
                                "is_internal": False,
                                "approve_draft_id": latest_draft["id"] if latest_draft else None,
                                "send_approved": True,
                            },
                        )
                        st.success("Approved reply sent and persisted to ticket history.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)
            with b2:
                if st.button("Regenerate AI Draft", use_container_width=True):
                    try:
                        with st.spinner("Retrieving KB docs & drafting..."):
                            client.generate_response(detail["id"], top_k=4, agent_guidance=guidance or None)
                        st.success("New grounded AI draft generated (held as Draft).")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)
            with b3:
                if st.button("Log Customer Reply", use_container_width=True, disabled=not edited_reply.strip()):
                    try:
                        client.add_message(
                            detail["id"],
                            {"content": edited_reply.strip(), "sender_type": "customer", "is_internal": False},
                        )
                        st.success("Customer follow-up recorded.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

        # --- TAB 2: AI Diagnosis & Retrieved Sources ---
        with tabs[1]:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Final Confidence", f"{detail['ai_confidence']:.2f}")
            m2.metric("Retrieval Score", f"{detail['retrieval_score']:.2f}")
            m3.metric("Grounding Score", f"{detail['grounding_score']:.2f}")
            m4.metric("Class. Quality", f"{detail['classification_quality']:.2f}")

            if detail.get("llm_self_confidence") is not None:
                st.caption(f"LLM self-reported confidence (advisory only, never blindly trusted): {detail['llm_self_confidence']:.2f}")

            st.markdown("**Probable Root Cause**")
            st.write(detail.get("probable_root_cause") or "Pending analysis.")

            st.markdown("**Suggested Troubleshooting Steps**")
            for step in detail.get("suggested_steps") or []:
                st.markdown(f"- {step}")

            st.divider()
            st.markdown("**Retrieved Knowledge-Base Sources**")
            draft_msgs = [m for m in detail.get("messages", []) if m["sender_type"] == "ai_draft"]
            sources = draft_msgs[-1].get("sources", []) if draft_msgs else []
            if sources:
                for src in sources:
                    st.markdown(
                        f"""
                        <div class="source-card">
                            <b>{html.escape(src.get('document_title', 'Document'))}</b>
                            · Page {src.get('page_number', 1)}
                            · <code>{html.escape(src.get('filename', ''))}</code>
                            · Relevance: <b>{src.get('relevance_score', 0):.3f}</b><br>
                            <div style="margin-top:0.35rem;color:#334155;">{_escape(src.get('excerpt', ''))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.warning("No sufficiently relevant knowledge-base chunks were retrieved for this ticket.")

        # --- TAB 3: Lifecycle, Assignment, Notes, Escalate, Resolve ---
        with tabs[2]:
            lc1, lc2 = st.columns(2)
            with lc1:
                st.markdown("#### Update Status / Priority / Assignment")
                new_status = st.selectbox(
                    "Ticket Status",
                    STATUS_OPTIONS,
                    index=STATUS_OPTIONS.index(detail["status"]) if detail["status"] in STATUS_OPTIONS else 0,
                    key=f"st_{detail['id']}",
                )
                prio_list = ["Low", "Medium", "High", "Urgent"]
                new_prio = st.selectbox(
                    "Priority",
                    prio_list,
                    index=prio_list.index(detail["priority"]) if detail["priority"] in prio_list else 1,
                    key=f"pr_{detail['id']}",
                )
                agent_map = {"(Keep current)": None, **{f"{a['name']} ({a['department']})": a["id"] for a in agents}}
                chosen_agent = st.selectbox("Assign To", list(agent_map.keys()), key=f"ag_{detail['id']}")
                if st.button("Save Ticket Updates", use_container_width=True):
                    payload = {"status": new_status, "priority": new_prio}
                    if agent_map[chosen_agent] is not None:
                        payload["assigned_agent_id"] = agent_map[chosen_agent]
                    try:
                        client.update_ticket(detail["id"], payload)
                        st.success("Ticket updated.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

                st.markdown("#### Add Internal Note")
                note_txt = st.text_area("Private staff note", key=f"note_{detail['id']}", height=90)
                if st.button("Add Internal Note", use_container_width=True, disabled=not note_txt.strip()):
                    try:
                        client.add_message(
                            detail["id"],
                            {"content": note_txt.strip(), "sender_type": "internal_note", "is_internal": True},
                        )
                        st.success("Internal note added.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

            with lc2:
                st.markdown("#### Manual Escalation")
                esc_reason = st.text_input("Escalation reason", key=f"escr_{detail['id']}")
                esc_action = st.text_input("Recommended human action", key=f"esca_{detail['id']}")
                if st.button("Escalate Ticket", use_container_width=True, disabled=not esc_reason.strip()):
                    try:
                        client.escalate_ticket(
                            detail["id"],
                            {"reason": esc_reason.strip(), "recommended_action": esc_action.strip() or None},
                        )
                        st.warning("Ticket escalated to specialist review.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

                st.markdown("#### Resolve Ticket")
                res_summary = st.text_area("Resolution summary", key=f"ress_{detail['id']}", height=90)
                close_now = st.checkbox("Close immediately after resolving", key=f"cl_{detail['id']}")
                if st.button("Mark Resolved", type="primary", use_container_width=True, disabled=len(res_summary.strip()) < 5):
                    try:
                        client.resolve_ticket(
                            detail["id"],
                            {"summary": res_summary.strip(), "close_immediately": close_now},
                        )
                        st.success("Ticket resolved and summary recorded.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

            if detail.get("resolution_summary"):
                rs = detail["resolution_summary"]
                st.success(
                    f"**Recorded Resolution:** {rs['summary']} "
                    f"(Time to resolve: {rs.get('resolution_time_minutes', 0):.1f} min)"
                )

        # --- TAB 4: Audit Log ---
        with tabs[3]:
            logs = detail.get("audit_logs", [])
            if logs:
                st.dataframe(
                    [
                        {
                            "Time (UTC)": l["created_at"][:19].replace("T", " "),
                            "Action": l["action"],
                            "Actor": l.get("actor_email") or l["actor_type"],
                            "Details": str(l.get("details", {})),
                        }
                        for l in logs
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No audit log events recorded yet.")
