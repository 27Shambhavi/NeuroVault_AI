"""Page 4: Knowledge Assistant (GraphRAG vs Vector-Only RAG chat with citations)."""

from __future__ import annotations

import streamlit as st

from frontend.api_client import ApiClientError
from frontend.ui_helpers import get_client, handle_api_error

st.title("💬 Knowledge Assistant")
st.caption("Query organizational runbooks, SOPs, and dependency context via GraphRAG or plain Vector RAG.")

c1, c2 = st.columns([1, 1])
with c1:
    mode = st.radio(
        "Retrieval Mode",
        options=["graphrag", "vector"],
        horizontal=True,
        help="graphrag traverses graph owners/incidents/systems; vector searches chunks only.",
    )
with c2:
    top_k = st.slider("Top-K Chunks", min_value=2, max_value=8, value=4)

if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

if st.button("Clear Chat"):
    st.session_state["chat_history"] = []
    st.rerun()

for msg in st.session_state["chat_history"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        meta = msg.get("meta")
        if meta:
            st.caption(f"Mode: `{meta['mode']}` | Grounded: `{meta['grounded']}`")
            if meta.get("recommended_contact"):
                cnt = meta["recommended_contact"]
                st.success(f"Recommended Active Contact: **{cnt['name']}** (`{cnt['id']}`, {cnt['role']})")
            if meta.get("cited_sources"):
                with st.expander(f"Cited Sources ({len(meta['cited_sources'])})"):
                    for s in meta["cited_sources"]:
                        st.markdown(f"- **`{s['doc_id']} / {s['chunk_id']}`** ({s['doc_title']}, score={s['score']})")
                        st.caption(s["excerpt"])
            if meta.get("graph_paths_used"):
                with st.expander(f"Graph Paths Used ({len(meta['graph_paths_used'])})"):
                    for p in meta["graph_paths_used"]:
                        st.code(p, language="text")

prompt = st.chat_input("Ask about failover runbooks, settlements, token rotation, or past incidents...")
if prompt:
    st.session_state["chat_history"].append({"role": "user", "content": prompt})
    client = get_client()
    try:
        res = client.chat(question=prompt, mode=mode, top_k=top_k)
    except ApiClientError as exc:
        handle_api_error(exc)
        st.stop()

    st.session_state["chat_history"].append(
        {
            "role": "assistant",
            "content": res["answer"],
            "meta": {
                "mode": res["mode"],
                "grounded": res["grounded"],
                "cited_sources": res.get("cited_sources", []),
                "graph_paths_used": res.get("graph_paths_used", []),
                "recommended_contact": res.get("recommended_contact"),
            },
        }
    )
    st.rerun()
