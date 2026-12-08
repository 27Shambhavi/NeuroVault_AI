"""Phase 6 Part C tests: new backend endpoints (/analytics/resilience, /graph/*, GET /handover)
and mocked HTTP tests for frontend/api_client.py.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.main import app
from backend.services.auth_service import seed_demo_users
from frontend.api_client import ApiClientError, NeuroVaultApiClient
from tests.test_phase6_auth import Phase6AuthInMemoryGraphDB, _login_headers


class Phase6AnalyticsInMemoryGraphDB(Phase6AuthInMemoryGraphDB):
    """Extends Phase 6 auth mock DB with /analytics/resilience, /graph/*, and GET /handover queries."""

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "AS active_employees" in cypher and "AS departed_employees" in cypher:
            return [
                {
                    "active_employees": sum(1 for e in self.nodes["employees"] if e["status"] == "Active"),
                    "departed_employees": sum(1 for e in self.nodes["employees"] if e["status"] == "Departed"),
                }
            ]
        if "AS kind, count(p) AS total" in cypher:
            active_ids = self._active_emp_ids()
            backed_p = {r["to_id"] for r in self.rels["BACKUP_FOR_PROJECT"] if r["from_id"] in active_ids}
            backed_pr = {r["to_id"] for r in self.rels["BACKUP_FOR_PROCESS"] if r["from_id"] in active_ids}
            backed_s = {r["to_id"] for r in self.rels["BACKUP_FOR_SYSTEM"] if r["from_id"] in active_ids}
            return [
                {"kind": "Project", "total": len(self.nodes["projects"]), "backed": len(backed_p)},
                {"kind": "Process", "total": len(self.nodes["processes"]), "backed": len(backed_pr)},
                {"kind": "System", "total": len(self.nodes["systems"]), "backed": len(backed_s)},
            ]
        if "WHERE NOT (pr)-[:DOCUMENTED_IN]->(:Document)" in cypher:
            doc_procs = {r["from_id"] for r in self.rels["DOCUMENTED_IN_PROCESS"]}
            owner_map = {r["to_id"]: r["from_id"] for r in self.rels["OWNS_PROCESS"]}
            dept_filter = params.get("department_id")
            rows = []
            for pr in self.nodes["processes"]:
                if pr["id"] in doc_procs:
                    continue
                oid = owner_map.get(pr["id"])
                owner = self.emp_by_id.get(oid, {})
                dept = owner.get("department_id")
                if dept_filter and dept != dept_filter:
                    continue
                rows.append(
                    {
                        "id": pr["id"],
                        "name": pr["name"],
                        "criticality": pr["criticality"],
                        "owner_id": oid,
                        "owner_name": owner.get("name"),
                        "department_id": dept,
                    }
                )
            rows.sort(key=lambda x: (-x["criticality"], x["id"]))
            return rows
        if "WHERE size(holders) = 1" in cypher and "AS sole_holder_id" in cypher:
            active_ids = self._active_emp_ids()
            holders_by_skill: dict[str, list[str]] = {}
            for r in self.rels["HAS_SKILL"]:
                if r["from_id"] in active_ids:
                    holders_by_skill.setdefault(r["to_id"], []).append(r["from_id"])
            dept_filter = params.get("department_id")
            rows = []
            for sid, holders in holders_by_skill.items():
                if len(holders) != 1:
                    continue
                sole = self.emp_by_id[holders[0]]
                if dept_filter and sole.get("department_id") != dept_filter:
                    continue
                sk = self.skill_by_id[sid]
                rows.append(
                    {
                        "skill_id": sid,
                        "skill_name": sk["name"],
                        "category": sk["category"],
                        "sole_holder_id": sole["id"],
                        "sole_holder_name": sole["name"],
                        "department_id": sole.get("department_id"),
                    }
                )
            rows.sort(key=lambda x: x["skill_id"])
            return rows
        if "MATCH (d:Department)" in cypher and "AS active_employee_count" in cypher:
            dept_filter = params.get("department_id")
            rows = []
            for d in sorted(self.nodes["departments"], key=lambda x: x["id"]):
                if dept_filter and d["id"] != dept_filter:
                    continue
                emp_ids = [
                    e["id"]
                    for e in self.nodes["employees"]
                    if e["status"] == "Active" and e.get("department_id") == d["id"]
                ]
                rows.append(
                    {
                        "department_id": d["id"],
                        "department_name": d["name"],
                        "active_employee_count": len(emp_ids),
                        "employee_ids": emp_ids,
                    }
                )
            return rows
        if "AS load_score" in cypher:
            dept_filter = params.get("department_id")
            rows = []
            for e in self.nodes["employees"]:
                if e["status"] != "Active":
                    continue
                if dept_filter and e.get("department_id") != dept_filter:
                    continue
                eid = e["id"]
                p_cnt = sum(1 for r in self.rels["MANAGES"] if r["from_id"] == eid)
                pr_cnt = sum(1 for r in self.rels["OWNS_PROCESS"] if r["from_id"] == eid)
                c_cnt = sum(1 for r in self.rels["HANDLES"] if r["from_id"] == eid)
                rows.append({"id": eid, "load_score": p_cnt * 3 + pr_cnt * 2 + c_cnt * 2})
            rows.sort(key=lambda x: (-x["load_score"], x["id"]))
            return rows[: int(params.get("limit", 12))]
        if "WHERE n.id IS NOT NULL" in cypher and "labels(n)[0] AS label" in cypher:
            lbl = params["label"]
            dept_filter = params.get("department_id")
            bucket = {"Employee": "employees", "Project": "projects", "System": "systems", "Process": "processes"}[lbl]
            rows = []
            for item in sorted(self.nodes[bucket], key=lambda x: x["id"]):
                if lbl == "Employee" and dept_filter and item.get("department_id") != dept_filter:
                    continue
                rows.append({"id": item["id"], "name": item["name"], "label": lbl})
            return rows[: int(params.get("limit", 100))]
        if "MATCH (center {id: $node_id})" in cypher:
            nid = params["node_id"]
            lim = int(params.get("limit", 50))
            center = (
                self.emp_by_id.get(nid)
                or self.prj_by_id.get(nid)
                or self.sys_by_id.get(nid)
                or self.proc_by_id.get(nid)
            )
            if not center:
                return []
            center_group = (
                "Employee" if nid in self.emp_by_id else
                "Project" if nid in self.prj_by_id else
                "System" if nid in self.sys_by_id else "Process"
            )
            nodes_map = {
                nid: {
                    "id": nid,
                    "name": center["name"],
                    "group": center_group,
                    "status": center.get("status"),
                    "criticality": center.get("criticality"),
                }
            }
            edges = []
            if center_group == "Employee":
                for rel_name, bucket, target_map, grp in [
                    ("MANAGES", "MANAGES", self.prj_by_id, "Project"),
                    ("HANDLES", "HANDLES", self.cli_by_id, "Client"),
                    ("OWNS_PROCESS", "OWNS_PROCESS", self.proc_by_id, "Process"),
                ]:
                    for r in self.rels[bucket]:
                        if r["from_id"] == nid and len(edges) < lim:
                            tid = r["to_id"]
                            t = target_map[tid]
                            nodes_map[tid] = {
                                "id": tid,
                                "name": t["name"],
                                "group": grp,
                                "status": t.get("status"),
                                "criticality": t.get("criticality"),
                            }
                            edges.append({"source": nid, "target": tid, "type": rel_name})
            return [{"nodes": list(nodes_map.values()), "edges": edges}]
        if "MATCH (hc:HandoverCase)-[:FOR_EMPLOYEE]->(e:Employee)" in cypher:
            dept_filter = params.get("department_id")
            out = []
            for hc in sorted(self.cases.values(), key=lambda x: x["initiated_at"], reverse=True):
                emp = self.emp_by_id.get(hc["employee_id"], {})
                if dept_filter and emp.get("department_id") != dept_filter:
                    continue
                case_tasks = [t for t in self.tasks.values() if t["case_id"] == hc["id"]]
                out.append({"case_data": {**hc, "tasks": case_tasks}})
            return out[: int(params.get("limit", 50))]
        return super().run_query(cypher, parameters)


@pytest.fixture()
def analytics_context(monkeypatch):
    from tests.test_phase2_impact import _load_dataset_and_truth

    nodes, rels, gt = _load_dataset_and_truth()
    db = Phase6AnalyticsInMemoryGraphDB(nodes, rels)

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


@pytest.mark.real_auth
def test_resilience_graph_and_list_handover_endpoints_with_rbac(analytics_context):
    client, _, gt, passwords = analytics_context

    hr_hdr = _login_headers(client, "hr_admin", passwords["hr_admin"])
    mgr_hdr = _login_headers(client, "priya_mgr", passwords["priya_mgr"])
    emp_hdr = _login_headers(client, "dev_emp", passwords["dev_emp"])

    # Employee gets 403 on resilience, graph, and handover list
    assert client.get("/analytics/resilience", headers=emp_hdr).status_code == 403
    assert client.get("/graph/nodes", headers=emp_hdr).status_code == 403
    assert client.get("/graph/neighborhood/EMP-001", headers=emp_hdr).status_code == 403
    assert client.get("/handover", headers=emp_hdr).status_code == 403

    # HR sees full org resilience matching ground truth
    res_hr = client.get("/analytics/resilience", headers=hr_hdr)
    assert res_hr.status_code == 200
    data = res_hr.json()
    assert data["undocumented_processes_count"] == len(gt["undocumented_processes"])
    assert data["unique_skills_count"] == len(gt["single_holder_skills"])
    assert len(data["department_risk"]) == gt["counts"]["departments"]
    assert data["top_risk_employees"][0]["id"] == "EMP-001"

    # Manager (DEPT-001) gets department-scoped resilience & 403 on out-of-dept EMP-150 graph
    res_mgr = client.get("/analytics/resilience", headers=mgr_hdr)
    assert res_mgr.status_code == 200
    assert len(res_mgr.json()["department_risk"]) == 1
    assert client.get("/graph/neighborhood/EMP-001", headers=mgr_hdr).status_code == 200
    assert client.get("/graph/neighborhood/EMP-150", headers=mgr_hdr).status_code == 403

    # Graph Explorer node picker + 404
    assert client.get("/graph/nodes", params={"label": "Employee"}, headers=hr_hdr).status_code == 200
    assert client.get("/graph/neighborhood/EMP-999", headers=hr_hdr).status_code == 404

    # Handover list endpoint shows newly initiated case
    created = client.post("/handover/initiate", headers=hr_hdr, json={"employee_id": "EMP-001"}).json()
    listed = client.get("/handover", headers=hr_hdr)
    assert listed.status_code == 200
    assert any(c["case_id"] == created["case_id"] for c in listed.json())


def test_api_client_mocked_login_401_404_409_and_unreachable():
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/login":
            return httpx.Response(
                200,
                json={
                    "access_token": "tok-123",
                    "token_type": "bearer",
                    "expires_in_seconds": 3600,
                    "user": {"username": "hr_admin", "role": "HR", "department_id": None, "employee_id": "HR-001"},
                },
            )
        if request.url.path in {"/employees/EMP-001/impact", "/simulate-exit/EMP-001"}:
            if request.headers.get("Authorization") != "Bearer tok-123":
                return httpx.Response(401, json={"detail": "Token expired"})
            return httpx.Response(200, json={"employee": {"id": "EMP-001"}})
        if request.url.path == "/employees/EMP-999/impact":
            return httpx.Response(404, json={"detail": "Employee not found"})
        if request.url.path == "/handover/HC-1/complete":
            return httpx.Response(409, json={"detail": "Cannot complete in PLAN_READY"})
        return httpx.Response(500, json={"detail": "Unexpected"})

    mock_http = httpx.Client(transport=httpx.MockTransport(_handler))
    api = NeuroVaultApiClient(base_url="http://mockserver", http_client=mock_http)

    # 1. Login + authenticated request
    login_data = api.login("hr_admin", "secret")
    assert login_data["access_token"] == "tok-123"
    api.token = login_data["access_token"]
    assert api.simulate_exit("EMP-001")["employee"]["id"] == "EMP-001"

    # 2. 401 handling
    unauth_api = NeuroVaultApiClient(base_url="http://mockserver", token="bad", http_client=mock_http)
    with pytest.raises(ApiClientError) as exc_401:
        unauth_api._request("GET", "/employees/EMP-001/impact")
    assert exc_401.value.status_code == 401
    assert "log in again" in exc_401.value.message.lower()

    # 3. 404 handling
    with pytest.raises(ApiClientError) as exc_404:
        api._request("GET", "/employees/EMP-999/impact")
    assert exc_404.value.status_code == 404

    # 4. 409 handling
    with pytest.raises(ApiClientError) as exc_409:
        api.complete_handover("HC-1")
    assert exc_409.value.status_code == 409
    assert "PLAN_READY" in exc_409.value.message

    # 5. Unreachable backend -> friendly error (status_code=0)
    def _fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    down_api = NeuroVaultApiClient(
        base_url="http://127.0.0.1:9999",
        http_client=httpx.Client(transport=httpx.MockTransport(_fail_handler)),
    )
    with pytest.raises(ApiClientError) as exc_down:
        down_api.get_resilience()
    assert exc_down.value.status_code == 0
    assert "unreachable" in exc_down.value.message.lower()


def test_frontend_has_no_neo4j_driver_or_cypher():
    frontend_dir = ROOT_DIR / "frontend"
    for py_file in frontend_dir.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert "from neo4j" not in text and "import neo4j" not in text
        assert "MATCH (" not in text and "CREATE (" not in text and "MERGE (" not in text
