"""Page 3: Interactive Graph Explorer (PyVis 1-hop neighborhood with node cap)."""

from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from frontend.api_client import ApiClientError
from frontend.ui_helpers import (
    cached_get_graph_nodes,
    cached_get_neighborhood,
    current_scope,
    handle_api_error,
)

GROUP_COLORS = {
    "Employee": "#1f77b4",
    "Project": "#ff7f0e",
    "System": "#d62728",
    "Process": "#9467bd",
    "Client": "#2ca02c",
    "Skill": "#17becf",
    "Department": "#8c564b",
    "Document": "#7f7f7f",
    "Incident": "#e377c2",
    "Decision": "#bcbd22",
}

st.title("🕸️ Graph Explorer")
st.caption("Interactive 1-hop neighborhood viewer around a selected node (capped for speed).")

c1, c2, c3 = st.columns([1, 2, 1])
with c1:
    node_type = st.selectbox("Node Type", ["Employee", "Project", "System", "Process"])
with c3:
    node_cap = st.slider("Max Neighbor Edges", min_value=10, max_value=100, value=45)

try:
    scope, token, base_url = current_scope()
    node_options = cached_get_graph_nodes(scope, node_type, token, base_url)
except ApiClientError as exc:
    handle_api_error(exc)
    st.stop()

if not node_options:
    st.info("No nodes found for this filter.")
    st.stop()

label_map = {f"{n['id']} — {n['name']}": n["id"] for n in node_options}
with c2:
    chosen_label = st.selectbox("Select Center Node", list(label_map.keys()))
center_id = label_map[chosen_label]

try:
    graph_data = cached_get_neighborhood(scope, center_id, node_cap, token, base_url)
except ApiClientError as exc:
    handle_api_error(exc)
    st.stop()

st.caption(f"Showing {graph_data['node_count']} nodes and {graph_data['edge_count']} relationships around `{center_id}`.")

net = Network(height="560px", width="100%", directed=True, bgcolor="#ffffff", font_color="#222222")
net.barnes_hut(gravity=-4000, central_gravity=0.35, spring_length=130)

for n in graph_data["nodes"]:
    grp = n.get("group", "Unknown")
    is_center = n["id"] == center_id
    title = f"{grp}: {n['name']} ({n['id']})"
    if n.get("status"):
        title += f"\nStatus: {n['status']}"
    if n.get("criticality") is not None:
        title += f"\nCriticality: {n['criticality']}"
    net.add_node(
        n["id"],
        label=f"{n['name']}\n({n['id']})",
        title=title,
        color=GROUP_COLORS.get(grp, "#666666"),
        size=28 if is_center else 18,
        borderWidth=4 if is_center else 1,
    )

for e in graph_data["edges"]:
    net.add_edge(e["source"], e["target"], label=e["type"], arrows="to", font={"size": 10})

html_str = net.generate_html()
components.html(html_str, height=580, scrolling=False)
