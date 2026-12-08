"""Append-only Audit Log service backed by Neo4j :AuditLog nodes.

Records logins, handover workflow transitions, sensitive reads, and denied
access attempts. There are no API endpoints to update or delete audit entries.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from backend.database import Neo4jDatabase

logger = logging.getLogger(__name__)

CREATE_AUDIT_LOG_CYPHER = """
CREATE (a:AuditLog {
    id: $id,
    user: $user,
    role: $role,
    action: $action,
    target: $target,
    timestamp: $timestamp,
    result: $result,
    detail: $detail
})
RETURN a.id AS id
"""

LIST_AUDIT_LOGS_CYPHER = """
MATCH (a:AuditLog)
WHERE ($action IS NULL OR a.action = $action)
  AND ($user IS NULL OR a.user = $user)
RETURN a.id AS id,
       a.user AS user,
       a.role AS role,
       a.action AS action,
       a.target AS target,
       a.timestamp AS timestamp,
       a.result AS result,
       a.detail AS detail
ORDER BY a.timestamp DESC
LIMIT $limit
"""


def record_audit_event(
    db: Neo4jDatabase,
    user: str,
    role: str,
    action: str,
    target: str,
    result: str,
    detail: Optional[str] = None,
) -> dict[str, Any]:
    """Append an immutable audit log entry to the graph."""
    entry = {
        "id": f"AUD-{uuid.uuid4().hex[:10].upper()}",
        "user": user,
        "role": role,
        "action": action,
        "target": target,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "result": result,
        "detail": detail or "",
    }
    try:
        db.run_write(CREATE_AUDIT_LOG_CYPHER, entry)
    except Exception as exc:
        logger.warning("Failed to persist audit event %s: %s", action, exc)
    return entry


def list_audit_logs(
    db: Neo4jDatabase,
    limit: int = 100,
    action: Optional[str] = None,
    user: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Read recent audit log entries ordered newest-first."""
    return db.run_query(
        LIST_AUDIT_LOGS_CYPHER,
        {"limit": limit, "action": action, "user": user},
    )
