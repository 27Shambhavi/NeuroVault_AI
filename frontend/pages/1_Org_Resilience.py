"""Page 1: Organizational Resilience Dashboard."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from frontend.api_client import ApiClientError
from frontend.ui_helpers import cached_get_resilience, current_scope, handle_api_error

st.title("📊 Org Resilience Dashboard")
st.caption("Knowledge concentration, backup coverage, undocumented processes, and department-level risk.")

try:
    scope, token, base_url = current_scope()
    data = cached_get_resilience(scope, token, base_url)
except ApiClientError as exc:
    handle_api_error(exc)
    st.stop()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Active Employees", data["active_employees"], delta=f"{data['departed_employees']} Departed")
col2.metric("Overall Backup Coverage", f"{data['overall_backup_coverage_pct']}%")
col3.metric("Undocumented Processes", data["undocumented_processes_count"])
col4.metric("Single-Holder Skills", data["unique_skills_count"])

st.subheader("Backup Coverage by Asset Type")
cov_rows = [
    {"Asset Type": k, "Total": v["total"], "Backed Up": v["backed"], "Coverage %": v["coverage_pct"]}
    for k, v in data.get("backup_coverage", {}).items()
]
if cov_rows:
    st.dataframe(pd.DataFrame(cov_rows), use_container_width=True, hide_index=True)

st.subheader("Department Knowledge Risk & Gaps")
dept_df = pd.DataFrame(data.get("department_risk", []))
if not dept_df.empty:
    fig = px.bar(
        dept_df,
        x="department_name",
        y="avg_krs_score",
        color="undocumented_processes",
        labels={"department_name": "Department", "avg_krs_score": "Avg KRS (0-100)", "undocumented_processes": "Undoc. Processes"},
        title="Department-Level Average Knowledge Risk Score",
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(dept_df, use_container_width=True, hide_index=True)

left, right = st.columns(2)
with left:
    st.subheader("Top High-Risk Employees")
    top_df = pd.DataFrame(data.get("top_risk_employees", []))
    if not top_df.empty:
        st.dataframe(top_df, use_container_width=True, hide_index=True)
with right:
    st.subheader("Undocumented Processes")
    undoc_df = pd.DataFrame(data.get("undocumented_processes", []))
    if not undoc_df.empty:
        st.dataframe(undoc_df, use_container_width=True, hide_index=True)
    else:
        st.success("All processes in scope have linked documentation.")
