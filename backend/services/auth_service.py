"""JWT authentication, PBKDF2-HMAC-SHA256 password hashing, RBAC, and demo user seeder.

Password hashing uses Python standard-library `hashlib.pbkdf2_hmac('sha256', ...)`
with 260,000 iterations and a 16-byte random salt — zero native C/DLL dependencies
on Windows.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.config import Settings, get_settings
from backend.database import Neo4jDatabase, get_db
from backend.schemas import AuthenticatedUser
from backend.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)

PBKDF2_ITERATIONS = 260_000
_EPHEMERAL_SECRET: Optional[str] = None
_bearer_scheme = HTTPBearer(auto_error=False)

UPSERT_USER_CYPHER = """
MERGE (u:UserAccount {username: $username})
SET u.id = $id,
    u.password_hash = $password_hash,
    u.role = $role,
    u.department_id = $department_id,
    u.employee_id = $employee_id
RETURN u.username AS username, u.role AS role
"""

GET_USER_BY_USERNAME_CYPHER = """
MATCH (u:UserAccount {username: $username})
RETURN u.id AS id,
       u.username AS username,
       u.password_hash AS password_hash,
       u.role AS role,
       u.department_id AS department_id,
       u.employee_id AS employee_id
"""

GET_EMPLOYEE_DEPARTMENT_CYPHER = """
MATCH (e:Employee {id: $employee_id})
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
RETURN coalesce(d.id, e.department_id) AS department_id
"""

GET_CASE_EMPLOYEE_DEPARTMENT_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})-[:FOR_EMPLOYEE]->(e:Employee)
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
RETURN e.id AS employee_id, coalesce(d.id, e.department_id) AS department_id
"""


def _get_jwt_secret(settings: Optional[Settings] = None) -> str:
    global _EPHEMERAL_SECRET
    cfg = settings or get_settings()
    secret = (cfg.jwt_secret_key or "").strip()
    if not secret or secret == "change_this_to_a_long_random_secret_in_production":
        if _EPHEMERAL_SECRET is None:
            _EPHEMERAL_SECRET = secrets.token_urlsafe(32)
            logger.warning(
                "JWT_SECRET is not set in .env; generated an ephemeral runtime JWT secret."
            )
        return _EPHEMERAL_SECRET
    return secret


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt_bytes = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_bytes.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash in constant time."""
    try:
        scheme, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt_bytes = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False

    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    user: AuthenticatedUser,
    settings: Optional[Settings] = None,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, int]:
    """Create a signed JWT token with expiry."""
    cfg = settings or get_settings()
    ttl = expires_delta or timedelta(minutes=cfg.jwt_expire_minutes)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "role": user.role,
        "department_id": user.department_id,
        "employee_id": user.employee_id,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
    }
    token = jwt.encode(payload, _get_jwt_secret(cfg), algorithm=cfg.jwt_algorithm)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str, settings: Optional[Settings] = None) -> AuthenticatedUser:
    """Decode and validate a JWT Bearer token, raising HTTP 401 on failure."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, _get_jwt_secret(cfg), algorithms=[cfg.jwt_algorithm])
        return AuthenticatedUser(
            username=payload["sub"],
            role=payload["role"],
            department_id=payload.get("department_id"),
            employee_id=payload.get("employee_id"),
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    """FastAPI dependency extracting and verifying the JWT Bearer user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_access_token(credentials.credentials)


def require_roles(*allowed_roles: str) -> Callable[..., AuthenticatedUser]:
    """Dependency factory enforcing RBAC and auditing denied access attempts."""

    def _checker(
        user: AuthenticatedUser = Depends(get_current_user),
        db: Neo4jDatabase = Depends(get_db),
    ) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            record_audit_event(
                db=db,
                user=user.username,
                role=user.role,
                action="ACCESS_DENIED",
                target=",".join(allowed_roles),
                result="DENIED",
                detail=f"Role '{user.role}' lacks permission (requires {allowed_roles})",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this action.",
            )
        return user

    return _checker


def enforce_employee_scope(
    db: Neo4jDatabase,
    user: AuthenticatedUser,
    employee_id: str,
    action: str,
) -> None:
    """Ensure HR can view any employee and Managers can only view their own department."""
    if user.role == "HR":
        return
    if user.role != "Manager":
        record_audit_event(
            db=db,
            user=user.username,
            role=user.role,
            action="ACCESS_DENIED",
            target=employee_id,
            result="DENIED",
            detail=f"Role '{user.role}' denied on {action}",
        )
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    rows = db.run_query(GET_EMPLOYEE_DEPARTMENT_CYPHER, {"employee_id": employee_id})
    if not rows:
        # Let downstream service return 404 for unknown employee IDs
        return
    emp_dept = rows[0].get("department_id")
    if not user.department_id or emp_dept != user.department_id:
        record_audit_event(
            db=db,
            user=user.username,
            role=user.role,
            action="ACCESS_DENIED",
            target=employee_id,
            result="DENIED",
            detail=f"Manager department '{user.department_id}' cannot access department '{emp_dept}'",
        )
        raise HTTPException(
            status_code=403,
            detail=f"Managers can only access employees in their own department ({user.department_id}).",
        )


def enforce_case_department_scope(
    db: Neo4jDatabase,
    user: AuthenticatedUser,
    case_id: str,
    action: str,
) -> None:
    """Ensure Managers can only access/approve/reject cases in their own department."""
    if user.role == "HR":
        return
    if user.role != "Manager":
        record_audit_event(
            db=db, user=user.username, role=user.role, action="ACCESS_DENIED", target=case_id, result="DENIED"
        )
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    rows = db.run_query(GET_CASE_EMPLOYEE_DEPARTMENT_CYPHER, {"case_id": case_id})
    if not rows:
        return  # Downstream handler returns 404
    case_dept = rows[0].get("department_id")
    if not user.department_id or case_dept != user.department_id:
        record_audit_event(
            db=db,
            user=user.username,
            role=user.role,
            action="ACCESS_DENIED",
            target=case_id,
            result="DENIED",
            detail=f"Manager department '{user.department_id}' cannot access case in '{case_dept}'",
        )
        raise HTTPException(
            status_code=403,
            detail=f"Managers can only act on handover cases in department '{user.department_id}'.",
        )


def authenticate_user(db: Neo4jDatabase, username: str, password: str) -> Optional[AuthenticatedUser]:
    """Verify username and password against Neo4j :UserAccount and record audit log."""
    rows = db.run_query(GET_USER_BY_USERNAME_CYPHER, {"username": username})
    if not rows:
        record_audit_event(
            db=db,
            user=username,
            role="Unknown",
            action="LOGIN_FAILED",
            target="/auth/login",
            result="DENIED",
            detail="Unknown username",
        )
        return None

    rec = rows[0]
    if not verify_password(password, rec["password_hash"]):
        record_audit_event(
            db=db,
            user=username,
            role=rec["role"],
            action="LOGIN_FAILED",
            target="/auth/login",
            result="DENIED",
            detail="Invalid password",
        )
        return None

    auth_user = AuthenticatedUser(
        username=rec["username"],
        role=rec["role"],
        department_id=rec.get("department_id"),
        employee_id=rec.get("employee_id"),
    )
    record_audit_event(
        db=db,
        user=auth_user.username,
        role=auth_user.role,
        action="LOGIN_SUCCESS",
        target="/auth/login",
        result="SUCCESS",
    )
    return auth_user


def seed_demo_users(db: Neo4jDatabase) -> list[dict[str, str]]:
    """Seed demo HR, Manager, and Employee users reading passwords from env vars
    or generating strong random one-time passwords (never hardcoded).
    """
    specs = [
        ("USR-HR-001", "hr_admin", "HR", None, "HR-001", "DEMO_HR_PASSWORD"),
        ("USR-MGR-001", "priya_mgr", "Manager", "DEPT-001", "EMP-002", "DEMO_MANAGER_PASSWORD"),
        ("USR-EMP-001", "dev_emp", "Employee", "DEPT-006", "EMP-020", "DEMO_EMPLOYEE_PASSWORD"),
    ]
    seeded: list[dict[str, str]] = []
    for uid, username, role, dept_id, emp_id, env_var in specs:
        raw_pw = os.environ.get(env_var, "").strip()
        generated = False
        if not raw_pw:
            raw_pw = secrets.token_urlsafe(12)
            generated = True
        db.run_write(
            UPSERT_USER_CYPHER,
            {
                "id": uid,
                "username": username,
                "password_hash": hash_password(raw_pw),
                "role": role,
                "department_id": dept_id,
                "employee_id": emp_id,
            },
        )
        seeded.append(
            {
                "username": username,
                "role": role,
                "department_id": dept_id or "ALL",
                "password": raw_pw if generated else f"(from {env_var})",
            }
        )
    return seeded


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed demo RBAC users into Neo4j")
    parser.add_argument("--seed", action="store_true", help="Create/update demo HR, Manager, and Employee users")
    args = parser.parse_args()
    if not args.seed:
        parser.print_help()
        return 0

    db = Neo4jDatabase()
    try:
        db.verify_connectivity()
        db.apply_constraints()
        users = seed_demo_users(db)
        print("Seeded demo users (passwords printed once if auto-generated):")
        for u in users:
            print(f"  username={u['username']}  role={u['role']}  dept={u['department_id']}  password={u['password']}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
