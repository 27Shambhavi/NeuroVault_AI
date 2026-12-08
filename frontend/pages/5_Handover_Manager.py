"""Page 5: Agentic Handover Manager (never cached; enforces role controls & confirmation)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.api_client import ApiClientError
from frontend.ui_helpers import get_client, handle_api_error

st.title("📋 Handover Manager")
st.caption("Initiate exit handovers, approve/reject per responsibility, validate checklists, and apply completion.")

user = st.session_state.get("user") or {}
role = user.get("role", "Employee")
client = get_client()

# HR-only initiation panel (backend enforces 403 for non-HR)
if role == "HR":
    with st.expander("➕ Initiate New Handover Case (HR Only)", expanded=False):
        try:
            all_emps = client.list_employees(limit=200)
        except ApiClientError as exc:
            handle_api_error(exc)
            all_emps = []

        if all_emps:
            emp_opts = {f"{e['id']} — {e['name']} ({e['status']})": e["id"] for e in all_emps}
            pick = st.selectbox("Select Departing Employee", list(emp_opts.keys()), key="init_emp")
            if st.button("Initiate Handover Workflow", type="primary"):
                try:
                    created = client.initiate_handover(
                        employee_id=emp_opts[pick],
                        initiated_by=user.get("username", "HR"),
                    )
                    st.success(f"Created handover case `{created['case_id']}` (status: `{created['status']}`).")
                    st.rerun()
                except ApiClientError as exc:
                    handle_api_error(exc)

# Always fetch fresh cases (never cached)
try:
    cases = client.list_handover_cases(limit=50)
except ApiClientError as exc:
    handle_api_error(exc)
    st.stop()

if not cases:
    st.info("No handover cases found yet. HR can initiate a case above.")
    st.stop()

case_labels = {
    f"{c['case_id']} — {c['employee_name']} ({c['employee_id']}) [{c['status']}]": c
    for c in cases
}
selected_label = st.selectbox("Select Handover Case", list(case_labels.keys()))
case = case_labels[selected_label]
cid = case["case_id"]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Case Status", case["status"])
c2.metric("Employee", f"{case['employee_name']} ({case['employee_id']})")
c3.metric("No-Notice Mode", "Yes" if case["no_notice_departure"] else "No")
c4.metric("Tasks", len(case.get("tasks", [])))

st.markdown("**Checklist Summary**")
st.info(case.get("checklist_summary", ""))

if case.get("training_suggestions"):
    with st.expander("Suggested Training Sessions"):
        for s in case["training_suggestions"]:
            st.markdown(f"- {s}")

tasks = case.get("tasks", [])
if tasks:
    task_df = pd.DataFrame(
        [
            {
                "Task ID": t["id"],
                "Target": f"{t['target_name']} ({t['target_id']})",
                "Relation": t["responsibility_rel"],
                "Priority": t["priority"],
                "Status": t["status"],
                "Successor": f"{t.get('proposed_successor_name') or '-'} ({t.get('assigned_successor_id') or '-'})",
            }
            for t in tasks
        ]
    )
    st.dataframe(task_df, use_container_width=True, hide_index=True)

st.divider()
st.subheader("Workflow Actions")

# 1. Approve / Reject
if case["status"] == "PLAN_READY":
    act_left, act_right = st.columns(2)
    with act_left:
        st.markdown("#### Approve Responsibilities")
        approver_id = st.text_input("Approver ID", value=user.get("employee_id") or user.get("username", ""))
        app_reason = st.text_input("Approval Reason", value="Approved succession plan")
        approved_map = {}
        for t in tasks:
            approved_map[t["id"]] = st.checkbox(
                f"Approve {t['id']}: {t['target_name']} -> {t.get('proposed_successor_name')}",
                value=True,
                key=f"app_{cid}_{t['id']}",
            )
        if st.button("Approve Selected Tasks", type="primary"):
            decisions = [
                {"task_id": tid, "approved": ok}
                for tid, ok in approved_map.items()
            ]
            try:
                client.approve_handover(cid, approver_id=approver_id, reason=app_reason, decisions=decisions)
                st.success(f"Case `{cid}` approved.")
                st.rerun()
            except ApiClientError as exc:
                handle_api_error(exc)

    with act_right:
        st.markdown("#### Reject Plan")
        rej_reason = st.text_input("Rejection Reason", placeholder="Explain why this plan is rejected", key=f"rej_{cid}")
        if st.button("Reject Case"):
            try:
                client.reject_handover(
                    cid,
                    approver_id=user.get("employee_id") or user.get("username", ""),
                    reason=rej_reason or "Rejected by reviewer",
                )
                st.warning(f"Case `{cid}` rejected.")
                st.rerun()
            except ApiClientError as exc:
                handle_api_error(exc)

# 2. Validate
if case["status"] in {"APPROVED", "VALIDATING"}:
    st.markdown("#### Successor Checklist Validation")
    approved_tasks = [t for t in tasks if t["status"] == "APPROVED"]
    if approved_tasks:
        succ_ids = sorted({t["assigned_successor_id"] for t in approved_tasks if t.get("assigned_successor_id")})
        validator_id = st.selectbox("Validator (Assigned Successor)", succ_ids) if succ_ids else st.text_input("Validator ID")
        eligible_ids = [t["id"] for t in approved_tasks if t.get("assigned_successor_id") == validator_id]
        chosen_tids = st.multiselect("Completed Task IDs", eligible_ids, default=eligible_ids)
        val_notes = st.text_input("Validation Notes", value="Verified documentation and system access.")
        if st.button("Confirm Task Validation", type="primary"):
            try:
                client.validate_handover(cid, validator_id=validator_id, completed_task_ids=chosen_tids, notes=val_notes)
                st.success("Validated selected tasks.")
                st.rerun()
            except ApiClientError as exc:
                handle_api_error(exc)
    else:
        st.success("All approved tasks have been validated and are ready for completion.")

# 3. Complete (HR only + explicit confirmation checkbox)
if case["status"] == "VALIDATING" and role == "HR":
    st.markdown("#### Complete Handover & Mutate Graph Ownership (HR Only)")
    st.warning(
        "Completing this handover will write new `MANAGES` / `OWNS_PROCESS` / `BACKUP_FOR` / `HANDLES` "
        "relationships to Neo4j and mark the departing employee's status as `Departed`."
    )
    confirm_complete = st.checkbox(
        f"I confirm I want to permanently apply ownership transfers for case {cid}.",
        key=f"confirm_{cid}",
    )
    if st.button("Complete Handover", type="primary", disabled=not confirm_complete):
        try:
            client.complete_handover(cid)
            st.success(f"Case `{cid}` completed and ownership updated in Neo4j.")
            st.rerun()
        except ApiClientError as exc:
            handle_api_error(exc)
elif case["status"] == "COMPLETED":
    st.success(f"Case `{cid}` was completed at `{case.get('completed_at')}`.")
elif case["status"] == "REJECTED":
    st.error(f"Case `{cid}` was rejected: {case.get('rejection_reason')}")
