"""Knowledge Base Management Portal: upload, seed, search, chunk preview, reindex, and delete."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components.styles import render_hero
from frontend.utils.api_client import ApiClientError, SupportApiClient

KB_CATEGORIES = ["General", "Billing", "Technical Support", "Account Access", "Product Inquiry", "Bug Report"]


def render_knowledge_base(client: SupportApiClient) -> None:
    render_hero(
        "Knowledge Base & RAG Ingestion Portal",
        "Manage PDF, Markdown, and TXT documents indexed into ChromaDB with overlapping sliding-window chunks and metadata.",
    )

    tab_docs, tab_upload, tab_search = st.tabs(["Indexed Documents", "Upload / Seed Documents", "Semantic Search Playground"])

    # --- TAB 1: Document List, Chunk Preview, Reindex, Delete ---
    with tab_docs:
        filter_cat = st.selectbox("Filter by Category", ["All", *KB_CATEGORIES], key="kb_cat_filter")
        try:
            docs = client.list_documents(category=filter_cat)
        except ApiClientError as exc:
            st.error(exc.message)
            return

        if not docs:
            st.info("No documents indexed yet. Upload a document or click 'Index Sample Documents'.")
        else:
            df = pd.DataFrame(docs)[
                ["id", "title", "filename", "file_type", "category", "page_count", "chunk_count", "status", "embedding_mode", "is_demo"]
            ]
            st.dataframe(df, use_container_width=True, hide_index=True)

            doc_options = {f"#{d['id']} — {d['title']} ({d['filename']})": d for d in docs}
            chosen_label = st.selectbox("Inspect or manage document", list(doc_options.keys()), key="kb_pick")
            doc = doc_options[chosen_label]

            if doc.get("error_message"):
                st.error(f"Ingestion Error: {doc['error_message']}")

            a1, a2, a3 = st.columns([1.2, 1.0, 1.0])
            with a1:
                if st.button("Preview Indexed Chunks", use_container_width=True):
                    try:
                        chunks = client.get_document_chunks(doc["id"])
                        st.markdown(f"**{len(chunks)} chunks stored for `{doc['filename']}`**")
                        for ch in chunks:
                            with st.expander(f"Chunk #{ch['chunk_index']} · Page {ch.get('page_number', 1)} · {ch['token_estimate']} tok"):
                                st.code(ch["content"], language="markdown")
                    except ApiClientError as exc:
                        st.error(exc.message)
            with a2:
                if st.button("Re-Index Document", use_container_width=True):
                    try:
                        client.reindex_document(doc["id"])
                        st.success("Document re-chunked and re-indexed in ChromaDB.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)
            with a3:
                if st.button("Delete Document & Vectors", use_container_width=True):
                    try:
                        client.delete_document(doc["id"])
                        st.success("Document and ChromaDB vector entries deleted.")
                        st.rerun()
                    except ApiClientError as exc:
                        st.error(exc.message)

    # --- TAB 2: Upload & Seed ---
    with tab_upload:
        u_left, u_right = st.columns([1.5, 1.0])
        with u_left:
            st.markdown("#### Upload New Document (PDF, TXT, Markdown)")
            uploaded = st.file_uploader("Choose document", type=["pdf", "txt", "md"])
            title = st.text_input("Document Title (optional)", placeholder="Auto-derived from filename if blank")
            category = st.selectbox("Category", KB_CATEGORIES, key="kb_upload_cat")
            source = st.text_input("Source / Owner", value="internal_policy")
            if st.button("Upload & Index", type="primary", disabled=uploaded is None):
                try:
                    with st.spinner("Extracting text, chunking, embedding, and indexing into ChromaDB..."):
                        doc = client.upload_document(
                            filename=uploaded.name,
                            file_bytes=uploaded.getvalue(),
                            title=title,
                            category=category,
                            source=source,
                        )
                    st.success(f"Indexed **{doc['title']}** ({doc['chunk_count']} chunks, mode: `{doc['embedding_mode']}`).")
                except ApiClientError as exc:
                    st.error(exc.message)

        with u_right:
            st.markdown("#### Seed Sample Knowledge Base")
            st.write("Load built-in company policy, SSO/MFA, API/webhook, SLA, and PDF security handbooks idempotently.")
            if st.button("Index Sample Documents", use_container_width=True):
                try:
                    res = client.seed_samples()
                    st.success(f"Seeded: {res['seeded_count']} · Skipped duplicates: {res['skipped_count']}")
                    for err in res.get("errors", []):
                        st.error(err)
                except ApiClientError as exc:
                    st.error(exc.message)

    # --- TAB 3: Semantic Search Playground ---
    with tab_search:
        s1, s2, s3 = st.columns([2.2, 0.8, 1.0])
        with s1:
            q = st.text_input("Semantic Query", placeholder="e.g., How do I verify HMAC webhook signatures?")
        with s2:
            top_k = st.number_input("Top-K", min_value=1, max_value=15, value=4)
        with s3:
            s_cat = st.selectbox("Category", ["All", *KB_CATEGORIES], key="kb_search_cat")

        if st.button("Search Knowledge Base", type="primary", disabled=len(q.strip()) < 2):
            try:
                res = client.search_knowledge(q.strip(), top_k=int(top_k), category=s_cat)
                st.caption(f"Embedding mode: `{res['embedding_mode']}` · Returned {res['total_results']} result(s)")
                for r in res.get("results", []):
                    with st.expander(
                        f"[{r['relevance_score']:.3f}] {r['document_title']} (p.{r.get('page_number', 1)}) — {r['category']}",
                        expanded=True,
                    ):
                        st.write(r["content"])
                        st.caption(f"Chunk ID: `{r['chunk_id']}` · File: `{r['filename']}` · Source: `{r['source']}`")
            except ApiClientError as exc:
                st.error(exc.message)
