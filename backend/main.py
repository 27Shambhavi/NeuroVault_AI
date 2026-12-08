"""FastAPI application entrypoint for NeuroVault AI."""

from __future__ import annotations

from fastapi import Depends, FastAPI

from backend.database import Neo4jDatabase, get_db
from backend.routers import analytics, auth, chat, employees, handover, risk, successors

app = FastAPI(
    title="NeuroVault AI",
    description="Enterprise Knowledge Continuity & Employee Dependency Intelligence System",
    version="0.6.0",
)

app.include_router(auth.router)
app.include_router(analytics.router)
app.include_router(employees.router)
app.include_router(risk.router)
app.include_router(successors.router)
app.include_router(chat.router)
app.include_router(handover.router)


@app.get("/health", tags=["System"])
def health_check(db: Neo4jDatabase = Depends(get_db)):
    """Verify API availability and Neo4j connectivity."""
    try:
        info = db.verify_connectivity()
        return {"status": "ok", "neo4j": info}
    except Exception as exc:
        return {"status": "degraded", "neo4j_error": str(exc)}
