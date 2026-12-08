"""FastAPI router for JWT login, current user profile, and immutable audit logs."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database import Neo4jDatabase, get_db
from backend.schemas import AuditLogEntry, AuthenticatedUser, LoginRequest, TokenResponse
from backend.services.audit_service import list_audit_logs
from backend.services.auth_service import (
    authenticate_user,
    create_access_token,
    get_current_user,
    require_roles,
)

router = APIRouter(tags=["Auth & Audit"])


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Neo4jDatabase = Depends(get_db)):
    """Authenticate a user and issue a signed JWT Bearer token."""
    user = authenticate_user(db=db, username=payload.username, password=payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_in = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_seconds": expires_in,
        "user": user,
    }


@router.get("/auth/me", response_model=AuthenticatedUser)
def read_me(current_user: AuthenticatedUser = Depends(get_current_user)):
    """Return the authenticated user's claims."""
    return current_user


@router.get("/audit", response_model=list[AuditLogEntry])
def read_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    action: Optional[str] = Query(default=None),
    user: Optional[str] = Query(default=None),
    current_user: AuthenticatedUser = Depends(require_roles("HR")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Read immutable audit logs (HR-only)."""
    return list_audit_logs(db=db, limit=limit, action=action, user=user)
