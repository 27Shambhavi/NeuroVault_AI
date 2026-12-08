"""FastAPI router for GraphRAG and Vector-Only RAG Q&A."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.database import Neo4jDatabase, get_db
from backend.schemas import ChatRequest, ChatResponse
from backend.services.graphrag_service import answer_question

router = APIRouter(tags=["Knowledge Assistant"])


@router.post("/chat", response_model=ChatResponse)
def chat_with_knowledge_graph(payload: ChatRequest, db: Neo4jDatabase = Depends(get_db)):
    """Ask a question over ingested documents and organizational graph (GraphRAG or vector baseline)."""
    return answer_question(
        db=db,
        question=payload.question,
        mode=payload.mode,
        top_k=payload.top_k,
    )
