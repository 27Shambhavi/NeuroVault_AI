"""HTTP-only API client for the NeuroVault AI FastAPI backend.

No Neo4j driver, no Cypher queries, and no credentials are stored here.
"""

from __future__ import annotations

import os
from typing import Any, Optional

import httpx


def get_api_base_url() -> str:
    """Read backend URL from NEUROVAULT_API_URL env var (default http://127.0.0.1:8000)."""
    return os.environ.get("NEUROVAULT_API_URL", "http://127.0.0.1:8000").rstrip("/")


class ApiClientError(Exception):
    """User-friendly HTTP/network error raised by NeuroVaultApiClient."""

    def __init__(self, status_code: int, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.detail = detail


class NeuroVaultApiClient:
    """Thin httpx wrapper around the NeuroVault AI FastAPI endpoints."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
        http_client: Optional[httpx.Client] = None,
        timeout: float = 20.0,
    ) -> None:
        self.base_url = (base_url or get_api_base_url()).rstrip("/")
        self.token = token
        self.timeout = timeout
        self._injected_client = http_client

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            if self._injected_client is not None:
                resp = self._injected_client.request(
                    method, url, headers=self._headers(), params=params, json=json_body
                )
            else:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.request(
                        method, url, headers=self._headers(), params=params, json=json_body
                    )
        except httpx.RequestError as exc:
            raise ApiClientError(
                status_code=0,
                message=(
                    f"Backend API is unreachable at {self.base_url}. "
                    "Start it with: python -m uvicorn backend.main:app --reload --port 8000"
                ),
                detail=str(exc),
            ) from exc

        if resp.status_code < 400:
            return resp.json()

        detail = ""
        try:
            payload = resp.json()
            detail = str(payload.get("detail", ""))
        except Exception:
            detail = resp.text[:200]

        if resp.status_code == 401:
            msg = "Session expired or invalid credentials. Please log in again."
        elif resp.status_code == 403:
            msg = f"Access denied for your role. {detail}".strip()
        elif resp.status_code == 404:
            msg = f"Resource not found. {detail}".strip()
        elif resp.status_code == 409:
            msg = f"Invalid workflow transition: {detail}".strip()
        elif resp.status_code == 422:
            msg = f"Validation error: {detail}".strip()
        else:
            msg = f"Backend error ({resp.status_code}): {detail or 'Unexpected server error.'}"

        raise ApiClientError(status_code=resp.status_code, message=msg, detail=detail)

    # --- Auth ---
    def login(self, username: str, password: str) -> dict[str, Any]:
        return self._request("POST", "/auth/login", json_body={"username": username, "password": password})

    def get_me(self) -> dict[str, Any]:
        return self._request("GET", "/auth/me")

    # --- Resilience & Graph Explorer ---
    def get_resilience(self) -> dict[str, Any]:
        return self._request("GET", "/analytics/resilience")

    def get_graph_nodes(self, label: str = "Employee", limit: int = 100) -> list[dict[str, Any]]:
        return self._request("GET", "/graph/nodes", params={"label": label, "limit": limit})

    def get_graph_neighborhood(self, node_id: str, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", f"/graph/neighborhood/{node_id}", params={"limit": limit})

    # --- Employees, Impact, Risk, Successors ---
    def list_employees(self, limit: int = 200, status: Optional[str] = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        return self._request("GET", "/employees", params=params)

    def simulate_exit(self, employee_id: str) -> dict[str, Any]:
        return self._request("POST", f"/simulate-exit/{employee_id}")

    def get_risk(self, employee_id: str) -> dict[str, Any]:
        return self._request("GET", f"/risk/{employee_id}")

    def get_successors(self, employee_id: str, k: int = 5) -> dict[str, Any]:
        return self._request("GET", f"/successors/{employee_id}", params={"k": k})

    # --- Knowledge Assistant ---
    def chat(self, question: str, mode: str = "graphrag", top_k: int = 4) -> dict[str, Any]:
        return self._request(
            "POST",
            "/chat",
            json_body={"question": question, "mode": mode, "top_k": top_k},
        )

    # --- Handover Manager (never cached) ---
    def list_handover_cases(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._request("GET", "/handover", params={"limit": limit})

    def initiate_handover(self, employee_id: str, initiated_by: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/handover/initiate",
            json_body={"employee_id": employee_id, "initiated_by": initiated_by},
        )

    def approve_handover(
        self, case_id: str, approver_id: str, reason: str, decisions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/handover/{case_id}/approve",
            json_body={"approver_id": approver_id, "reason": reason, "decisions": decisions},
        )

    def reject_handover(self, case_id: str, approver_id: str, reason: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/handover/{case_id}/reject",
            json_body={"approver_id": approver_id, "reason": reason},
        )

    def validate_handover(
        self, case_id: str, validator_id: str, completed_task_ids: list[str], notes: str = ""
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/handover/{case_id}/validate",
            json_body={
                "validator_id": validator_id,
                "completed_task_ids": completed_task_ids,
                "notes": notes,
            },
        )

    def complete_handover(self, case_id: str) -> dict[str, Any]:
        return self._request("POST", f"/handover/{case_id}/complete")
