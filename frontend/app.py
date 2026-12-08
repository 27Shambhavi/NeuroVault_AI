"""NeuroVault AI Streamlit entrypoint: login screen + role-based page navigation.

Run with:
    python -m streamlit run frontend/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure repo root is on sys.path so `from frontend...` imports work cleanly
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st

from frontend.api_client import ApiClientError, NeuroVaultApiClient, get_api_base_url

st.set_page_config(
    page_title="NeuroVault AI",
    page_icon="🧠",
    layout="wide",
)


def _render_login() -> None:
    st.title("🧠 NeuroVault AI")
    st.caption("Enterprise Knowledge Continuity & Employee Dependency Intelligence")
    st.info(
        f"Connected backend: `{get_api_base_url()}` (set `NEUROVAULT_API_URL` to override). "
        "Seed demo accounts with `python -m backend.services.auth_service --seed`."
    )

    with st.form("login_form"):
        username = st.text_input("Username", placeholder="hr_admin / priya_mgr / dev_emp")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log In", type="primary")

    if submitted:
        if not username.strip() or not password:
            st.warning("Please enter both username and password.")
            return
        client = NeuroVaultApiClient()
        try:
            data = client.login(username=username.strip(), password=password)
        except ApiClientError as exc:
            st.error(exc.message)
            return

        # Store JWT strictly in st.session_state (never written to disk)
        st.session_state["access_token"] = data["access_token"]
        st.session_state["user"] = data["user"]
        st.rerun()


def main() -> None:
    if not st.session_state.get("access_token") or not st.session_state.get("user"):
        _render_login()
        return

    user = st.session_state["user"]
    role = user.get("role", "Employee")

    with st.sidebar:
        st.markdown(f"**Signed in as:** `{user.get('username')}`")
        st.markdown(f"**Role:** `{role}`")
        if user.get("department_id"):
            st.markdown(f"**Department:** `{user.get('department_id')}`")
        if st.button("Log Out", use_container_width=True):
            st.session_state.clear()
            st.rerun()

    # Role-based navigation (cosmetic UI convenience; FastAPI 401/403 is the real security boundary)
    pages_dir = Path(__file__).resolve().parent / "pages"
    assistant_page = st.Page(
        str(pages_dir / "4_Knowledge_Assistant.py"),
        title="Knowledge Assistant",
        icon="💬",
    )

    if role == "Employee":
        nav = st.navigation([assistant_page])
    else:
        nav = st.navigation(
            [
                st.Page(str(pages_dir / "1_Org_Resilience.py"), title="Org Resilience Dashboard", icon="📊"),
                st.Page(str(pages_dir / "2_Exit_Simulator.py"), title="Employee Exit Simulator", icon="🧪"),
                st.Page(str(pages_dir / "3_Graph_Explorer.py"), title="Graph Explorer", icon="🕸️"),
                assistant_page,
                st.Page(str(pages_dir / "5_Handover_Manager.py"), title="Handover Manager", icon="📋"),
            ]
        )
    nav.run()


if __name__ == "__main__":
    main()
