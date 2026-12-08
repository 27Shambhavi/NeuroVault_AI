"""Shared Streamlit session, error handling, and short-TTL read-only caching helpers.

Never caches Handover Manager calls or user-specific auth/audit state.
"""

from __future__ import annotations

import hashlib
from typing import Any

import streamlit as st

from frontend.api_client import ApiClientError, NeuroVaultApiClient, get_api_base_url


def get_client() -> NeuroVaultApiClient:
    """Build an API client using the JWT stored only in st.session_state."""
    return NeuroVaultApiClient(
        base_url=get_api_base_url(),
        token=st.session_state.get("access_token"),
    )


def handle_api_error(exc: ApiClientError) -> None:
    """Display friendly messages for 401/403/404/409/network errors without stack traces."""
    if exc.status_code == 401:
        st.session_state.pop("access_token", None)
        st.session_state.pop("user", None)
        st.warning(exc.message)
        st.stop()
    elif exc.status_code in {403, 409}:
        st.warning(exc.message)
    else:
        st.error(exc.message)


def _scope_key() -> str:
    user = st.session_state.get("user") or {}
    token = st.session_state.get("access_token") or ""
    tok_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]
    return f"{user.get('role')}:{user.get('department_id')}:{tok_digest}"


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_resilience(_scope: str, token: str, base_url: str) -> dict[str, Any]:
    return NeuroVaultApiClient(base_url=base_url, token=token).get_resilience()


@st.cache_data(ttl=30, show_spinner=False)
def cached_list_employees(_scope: str, token: str, base_url: str) -> list[dict[str, Any]]:
    return NeuroVaultApiClient(base_url=base_url, token=token).list_employees(limit=200)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_graph_nodes(_scope: str, label: str, token: str, base_url: str) -> list[dict[str, Any]]:
    return NeuroVaultApiClient(base_url=base_url, token=token).get_graph_nodes(label=label, limit=150)


@st.cache_data(ttl=30, show_spinner=False)
def cached_get_neighborhood(_scope: str, node_id: str, limit: int, token: str, base_url: str) -> dict[str, Any]:
    return NeuroVaultApiClient(base_url=base_url, token=token).get_graph_neighborhood(
        node_id=node_id, limit=limit
    )


def current_scope() -> tuple[str, str, str]:
    """Return (scope_key, token, base_url) for short-TTL GET caches."""
    return (
        _scope_key(),
        st.session_state.get("access_token", ""),
        get_api_base_url(),
    )
