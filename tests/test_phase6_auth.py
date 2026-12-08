"""Phase 6 Part A tests: JWT auth, PBKDF2 hashing, RBAC (HR/Manager/Employee), and audit log."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.database import get_db
from backend.main import app
from backend.schemas import AuthenticatedUser
from backend.services.auth_service import (
    create_access_token,
    hash_password,
    seed_demo_users,
    verify_password,
)
from tests.test_phase2_impact import _load_dataset_and_truth
from tests.test_phase5_handover import Phase5InMemoryGraphDB


class Phase6AuthInMemoryGraphDB(Phase5InMemoryGraphDB):
    """Extends Phase 5 in-memory graph with UserAccount and append-only AuditLog storage."""

    def __init__(self, nodes: dict[str, Any], rels: dict[str, Any]) -> None:
        super().__init__(nodes, rels)
        self.users: dict[str, dict[str, Any]] = {}
        self.audit_logs: list[dict[str, Any]] = []

    def run_write(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "MERGE (u:UserAccount {username: $username})" in cypher:
            uname = params["username"]
            self.users[uname] = dict(params)
            return [{"username": uname, "role": params["role"]}]
        if "CREATE (a:AuditLog {" in cypher:
            self.audit_logs.append(dict(params))
            return [{"id": params["id"]}]
        return super().run_write(cypher, parameters)

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "MATCH (u:UserAccount {username: $username})" in cypher:
            u = self.users.get(params["username"])
            return [dict(u)] if u else []
        if "MATCH (a:AuditLog)" in cypher:
            rows = list(reversed(self.audit_logs))
            if params.get("action"):
                rows = [r for r in rows if r["action"] == params["action"]]
            if params.get("user"):
                rows = [r for r in rows if r["user"] == params["user"]]
            return rows[: int(params.get("limit", 100))]
        if "RETURN coalesce(d.id, e.department_id) AS department_id" in cypher:
            e = self.emp_by_id.get(params["employee_id"])
            return [{"department_id": e.get("department_id")}] if e else []
        if "MATCH (hc:HandoverCase {id: $case_id})-[:FOR_EMPLOYEE]->(e:Employee)" in cypher:
            hc = self.cases.get(params["case_id"])
            if not hc:
                return []
            e = self.emp_by_id.get(hc["employee_id"])
            return [{"employee_id": hc["employee_id"], "department_id": e.get("department_id") if e else None}]
        return super().run_query(cypher, parameters)


@pytest.fixture()
def auth_context(monkeypatch):
    nodes, rels, gt = _load_dataset_and_truth()
    db = Phase6AuthInMemoryGraphDB(nodes, rels)

    # Supply ephemeral runtime demo passwords via env vars (never hardcoded)
    hr_pw = secrets.token_urlsafe(12)
    mgr_pw = secrets.token_urlsafe(12)
    emp_pw = secrets.token_urlsafe(12)
    monkeypatch.setenv("DEMO_HR_PASSWORD", hr_pw)
    monkeypatch.setenv("DEMO_MANAGER_PASSWORD", mgr_pw)
    monkeypatch.setenv("DEMO_EMPLOYEE_PASSWORD", emp_pw)

    seed_demo_users(db)

    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    yield client, db, gt, {"hr_admin": hr_pw, "priya_mgr": mgr_pw, "dev_emp": emp_pw}
    app.dependency_overrides.clear()


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_pbkdf2_password_hashing():
    pw = secrets.token_urlsafe(14)
    hashed = hash_password(pw)
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password(pw, hashed) is True
    assert verify_password(pw + "wrong", hashed) is False


@pytest.mark.real_auth
def test_401_missing_invalid_and_expired_token(auth_context):
    client, db, _, _ = auth_context

    # Missing token -> 401 across protected endpoints
    assert client.get("/employees").status_code == 401
    assert client.get("/employees/EMP-001/impact").status_code == 401
    assert client.get("/risk/EMP-001").status_code == 401
    assert client.post("/chat", json={"question": "test question"}).status_code == 401
    assert client.post("/handover/initiate", json={"employee_id": "EMP-001"}).status_code == 401
    assert client.get("/audit").status_code == 401

    # Invalid token -> 401
    bad_hdr = {"Authorization": "Bearer not.a.valid.jwt"}
    assert client.get("/auth/me", headers=bad_hdr).status_code == 401

    # Expired token -> 401
    expired_token, _ = create_access_token(
        AuthenticatedUser(username="hr_admin", role="HR"),
        expires_delta=timedelta(seconds=-10),
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401

    # Failed login writes LOGIN_FAILED audit entry
    bad_login = client.post("/auth/login", json={"username": "hr_admin", "password": "wrong-password"})
    assert bad_login.status_code == 401
    assert any(a["action"] == "LOGIN_FAILED" and a["result"] == "DENIED" for a in db.audit_logs)


@pytest.mark.real_auth
def test_403_rbac_for_employee_manager_and_hr(auth_context):
    client, db, _, passwords = auth_context

    emp_hdr = _login_headers(client, "dev_emp", passwords["dev_emp"])
    mgr_hdr = _login_headers(client, "priya_mgr", passwords["priya_mgr"])
    hr_hdr = _login_headers(client, "hr_admin", passwords["hr_admin"])

    # Employee: allowed on /chat & /auth/me, 403 everywhere else
    assert client.get("/auth/me", headers=emp_hdr).status_code == 200
    assert client.post("/chat", headers=emp_hdr, json={"question": "test question", "mode": "graphrag"}).status_code == 200
    assert client.get("/employees", headers=emp_hdr).status_code == 403
    assert client.get("/employees/EMP-001/impact", headers=emp_hdr).status_code == 403
    assert client.get("/risk/EMP-001", headers=emp_hdr).status_code == 403
    assert client.post("/handover/initiate", headers=emp_hdr, json={"employee_id": "EMP-001"}).status_code == 403
    assert client.get("/audit", headers=emp_hdr).status_code == 403

    # Manager (DEPT-001): allowed on EMP-001 (DEPT-001), 403 on EMP-150 (DEPT-003), 403 on HR-only initiate/audit
    assert client.get("/employees/EMP-001/impact", headers=mgr_hdr).status_code == 200
    assert client.get("/risk/EMP-001", headers=mgr_hdr).status_code == 200
    assert client.get("/employees/EMP-150/impact", headers=mgr_hdr).status_code == 403
    assert client.get("/risk/EMP-150", headers=mgr_hdr).status_code == 403
    assert client.post("/handover/initiate", headers=mgr_hdr, json={"employee_id": "EMP-001"}).status_code == 403
    assert client.get("/audit", headers=mgr_hdr).status_code == 403

    # HR initiates a DEPT-001 handover case -> Manager (DEPT-001) can approve it, but NOT complete it!
    case = client.post("/handover/initiate", headers=hr_hdr, json={"employee_id": "EMP-001"}).json()
    cid = case["case_id"]
    decisions = [{"task_id": t["id"], "approved": True} for t in case["tasks"]]
    assert (
        client.post(
            f"/handover/{cid}/approve",
            headers=mgr_hdr,
            json={"approver_id": "EMP-002", "reason": "Dept manager approval", "decisions": decisions},
        ).status_code
        == 200
    )
    assert client.post(f"/handover/{cid}/complete", headers=mgr_hdr).status_code == 403


@pytest.mark.real_auth
def test_audit_log_entries_written_and_immutable_via_api(auth_context):
    client, db, _, passwords = auth_context
    hr_hdr = _login_headers(client, "hr_admin", passwords["hr_admin"])

    assert client.get("/employees/EMP-001/impact", headers=hr_hdr).status_code == 200
    assert client.get("/risk/EMP-001", headers=hr_hdr).status_code == 200
    assert client.post("/handover/initiate", headers=hr_hdr, json={"employee_id": "EMP-001"}).status_code == 200

    audit_resp = client.get("/audit", headers=hr_hdr)
    assert audit_resp.status_code == 200
    entries = audit_resp.json()
    actions = {e["action"] for e in entries}
    assert {"LOGIN_SUCCESS", "VIEW_IMPACT", "VIEW_RISK", "HANDOVER_INITIATE"}.issubset(actions)
    for e in entries:
        assert e["user"] == "hr_admin"
        assert e["role"] == "HR"
        assert e["timestamp"]
        assert e["result"] == "SUCCESS"

    # Audit log cannot be edited or deleted through the API
    assert client.delete("/audit", headers=hr_hdr).status_code in {404, 405}
    assert client.put("/audit", headers=hr_hdr, json={}).status_code in {404, 405}
    assert client.patch("/audit", headers=hr_hdr, json={}).status_code in {404, 405}
