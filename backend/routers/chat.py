"""FastAPI router for GraphRAG and Vector-Only RAG Q&A."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.database import Neo4jDatabase, get_db
from backend.schemas import AuthenticatedUser, ChatRequest, ChatResponse
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import require_roles
from backend.services.graphrag_service import answer_question

router = APIRouter(tags=["Knowledge Assistant"])


@router.post("/chat", response_model=ChatResponse)
def chat_with_knowledge_graph(
    payload: ChatRequest,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager", "Employee")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Ask a question over ingested documents and organizational graph (GraphRAG or vector baseline)."""
    result = answer_question(
        db=db,
        question=payload.question,
        mode=payload.mode,
        top_k=payload.top_k,
    )
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="CHAT_QUERY",
        target=payload.mode,
        result="SUCCESS",
        detail=payload.question[:120],
    )
    return result
