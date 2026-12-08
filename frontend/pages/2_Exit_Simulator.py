"""Page 2: Employee Exit Simulator (Read-Only Impact, KRS Gauge, Successors)."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from frontend.api_client import ApiClientError
from frontend.ui_helpers import cached_list_employees, current_scope, get_client, handle_api_error

st.title("🧪 Employee Exit Simulator")
st.caption("Simulate an employee departure (strictly read-only) to inspect SPOFs, KRS gauge, and top successors.")

try:
    scope, token, base_url = current_scope()
    employees = cached_list_employees(scope, token, base_url)
except ApiClientError as exc:
    handle_api_error(exc)
    st.stop()

if not employees:
    st.info("No employees visible for your role/department.")
    st.stop()

options = {f"{e['id']} — {e['name']} ({e['role']}, {e['status']})": e["id"] for e in employees}
selected_label = st.selectbox("Select Employee to Simulate Exit", list(options.keys()))
selected_id = options[selected_label]
top_k = st.slider("Top-K Successor Candidates", min_value=3, max_value=15, value=5)

if st.button("Run Exit Simulation", type="primary"):
    client = get_client()
    try:
        sim = client.simulate_exit(selected_id)
        risk = client.get_risk(selected_id)
        succ = client.get_successors(selected_id, k=top_k)
    except ApiClientError as exc:
        handle_api_error(exc)
        st.stop()

    impact = sim["impact"]
    summary = impact["summary"]

    for warn in impact.get("warnings", []):
        st.warning(warn)

    # Top row: KRS Gauge + Factor Breakdown
    g_col, f_col = st.columns([1, 1.3])
    with g_col:
        krs_val = risk["knowledge_risk_score"]
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=krs_val,
                title={"text": f"Knowledge Risk Score ({risk['risk_level']})"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#d9534f" if krs_val >= 75 else "#f0ad4e" if krs_val >= 50 else "#5bc0de"},
                    "steps": [
                        {"range": [0, 25], "color": "#e8f5e9"},
                        {"range": [25, 50], "color": "#fff8e1"},
                        {"range": [50, 75], "color": "#ffe0b2"},
                        {"range": [75, 100], "color": "#ffebee"},
                    ],
                },
            )
        )
        fig_gauge.update_layout(height=300, margin=dict(l=20, r=20, t=50, b=10))
        st.plotly_chart(fig_gauge, use_container_width=True)
        st.caption(risk["explanation"])

    with f_col:
        factors = risk["factors"]
        factor_df = pd.DataFrame(
            [
                {"Factor": "Dependency (0.30)", "Score": factors["dependency"]},
                {"Factor": "Unique Knowledge (0.25)", "Score": factors["unique_knowledge"]},
                {"Factor": "Backup Shortage (0.20)", "Score": factors["backup_shortage"]},
                {"Factor": "Documentation Gaps (0.15)", "Score": factors["documentation_gaps"]},
                {"Factor": "Transfer Deficit (0.10)", "Score": factors["transfer_deficit"]},
            ]
        )
        fig_bar = go.Figure(
            go.Bar(x=factor_df["Score"], y=factor_df["Factor"], orientation="h", marker_color="#4c78a8")
        )
        fig_bar.update_layout(
            title="KRS Factor Breakdown (0-100)",
            xaxis=dict(range=[0, 100]),
            height=300,
            margin=dict(l=20, r=20, t=45, b=20),
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    # Impact Summary Metrics
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Projects (SPOF)", f"{summary['affected_projects']} ({summary['spof_projects']})")
    m2.metric("Clients (SPOF)", f"{summary['affected_clients']} ({summary['spof_clients']})")
    m3.metric("Systems (SPOF)", f"{summary['affected_systems']} ({summary['spof_systems']})")
    m4.metric("Processes (Undoc)", f"{summary['affected_processes']} ({summary['undocumented_processes']})")
    m5.metric("Unique Skills", summary["unique_skills"])

    t1, t2, t3, t4, t5 = st.tabs(["Projects", "Clients", "Systems", "Processes", "Unique Skills"])
    with t1:
        st.dataframe(pd.DataFrame(impact["projects"]), use_container_width=True, hide_index=True)
    with t2:
        st.dataframe(pd.DataFrame(impact["clients"]), use_container_width=True, hide_index=True)
    with t3:
        st.dataframe(pd.DataFrame(impact["systems"]), use_container_width=True, hide_index=True)
    with t4:
        st.dataframe(pd.DataFrame(impact["processes"]), use_container_width=True, hide_index=True)
    with t5:
        st.dataframe(pd.DataFrame(impact["unique_skills"]), use_container_width=True, hide_index=True)

    st.subheader(f"Top-{top_k} Recommended Active Successors")
    cand_rows = []
    for c in succ["candidates"]:
        f = c["factors"]
        cand_rows.append(
            {
                "ID": c["employee"]["id"],
                "Name": c["employee"]["name"],
                "Role": c["employee"]["role"],
                "Dept": c["employee"].get("department_id"),
                "Total Score": c["total_score"],
                "Skill Sim (35%)": f["skill_similarity"],
                "Project Exp (25%)": f["project_experience"],
                "Domain (15%)": f["domain_knowledge"],
                "Exp (10%)": f["experience_level"],
                "Avail (10%)": f["availability"],
                "Transfer (5%)": f["transfer_readiness"],
                "Mentored": c["mentored_by_target"],
            }
        )
    st.dataframe(pd.DataFrame(cand_rows), use_container_width=True, hide_index=True)
