"""GraphRAG and Vector-Only RAG retrieval service for NeuroVault AI.

Uses `neo4j-graphrag` (`VectorCypherRetriever` and `VectorRetriever`) when
connected to a live Neo4j Driver, with a matching plain-Cypher fallback for
read-only in-memory test databases.

Rules enforced:
- Every answer cites retrieved documents and chunk IDs.
- Returns "Not enough information in the available records" when retrieved
  context lacks sufficient support (never invents procedures).
- Recommended contact person is ALWAYS an Active employee (never Departed).
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal, Optional

from neo4j_graphrag.retrievers import VectorCypherRetriever, VectorRetriever
from neo4j_graphrag.types import RetrieverResultItem

from backend.config import Settings, get_settings
from backend.database import Neo4jDatabase
from backend.ingestion.embedding_generator import EmbeddingGenerator, get_embedder

logger = logging.getLogger(__name__)

NO_ANSWER_MESSAGE = "Not enough information in the available records"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "of", "on", "or", "our", "should",
    "that", "the", "this", "to", "what", "when", "where", "which", "who", "why",
    "with", "would", "about", "into", "if", "we", "you", "they", "their",
}

# Used inside neo4j_graphrag.retrievers.VectorCypherRetriever (append after YIELD node, score)
GRAPHRAG_TRAVERSAL_TAIL = """
MATCH (doc:Document)-[:HAS_CHUNK]->(node)
OPTIONAL MATCH (author:Employee)-[:AUTHORED]->(doc)
OPTIONAL MATCH (linked)-[:DOCUMENTED_IN]->(doc)
WHERE linked:Project OR linked:Process OR linked:System
OPTIONAL MATCH (doc)-[:MENTIONS_SYSTEM]->(msys:System)
WITH node, score, doc, author,
     [x IN collect(DISTINCT linked) + collect(DISTINCT msys) WHERE x IS NOT NULL] AS entities
OPTIONAL MATCH (inc:Incident)-[:AFFECTS]->(ent)
WHERE ent IN entities
OPTIONAL MATCH (resolver:Employee)-[:RESOLVED]->(inc)
WHERE resolver.status = "Active"
OPTIONAL MATCH (owner:Employee)-[:MANAGES|OWNS_PROCESS|BACKUP_FOR]->(ent)
WHERE ent IN entities AND owner.status = "Active"
OPTIONAL MATCH (author)-[:WORKS_IN]->(dept:Department)<-[:WORKS_IN]-(peer:Employee)
WHERE peer.status = "Active" AND (author IS NULL OR peer.id <> author.id)
WITH node, score, doc, author, entities,
     collect(DISTINCT inc) AS incidents,
     collect(DISTINCT resolver) AS resolvers,
     collect(DISTINCT owner) AS owners,
     collect(DISTINCT peer)[0..2] AS peers
RETURN node.id AS chunk_id,
       node.text AS chunk_text,
       node.chunk_index AS chunk_index,
       score,
       doc.id AS doc_id,
       doc.title AS doc_title,
       doc.doc_type AS doc_type,
       CASE WHEN author IS NOT NULL THEN {
           id: author.id, name: author.name, role: author.role, status: author.status
       } ELSE NULL END AS author,
       [e IN entities | {
           id: e.id,
           name: e.name,
           labels: labels(e),
           criticality: e.criticality
       }] AS linked_entities,
       [i IN incidents | {
           id: i.id, title: i.title, severity: i.severity
       }] AS related_incidents,
       [c IN (
           (CASE WHEN author IS NOT NULL AND author.status = "Active" THEN [author] ELSE [] END)
           + owners + resolvers + peers
       ) WHERE c IS NOT NULL | {
           id: c.id, name: c.name, role: c.role, status: c.status
       }] AS active_contacts
"""

GRAPHRAG_FALLBACK_CYPHER = (
    "CALL db.index.vector.queryNodes($index_name, $top_k, $query_vector) YIELD node, score\n"
    + GRAPHRAG_TRAVERSAL_TAIL
)

VECTOR_ONLY_FALLBACK_CYPHER = """
CALL db.index.vector.queryNodes($index_name, $top_k, $query_vector) YIELD node, score
MATCH (doc:Document)-[:HAS_CHUNK]->(node)
RETURN node.id AS chunk_id,
       node.text AS chunk_text,
       node.chunk_index AS chunk_index,
       score,
       doc.id AS doc_id,
       doc.title AS doc_title,
       doc.doc_type AS doc_type
ORDER BY score DESC
"""

CHAT_SYSTEM_PROMPT = """You are NeuroVault AI, an enterprise knowledge continuity assistant.
Answer the user's question strictly using ONLY the provided Retrieved Records below.
RULES:
1. Cite specific document and chunk IDs inline in brackets, e.g. [DOC-001 / DOC-001-CHK-000].
2. NEVER invent procedures, commands, owners, or facts not present in the Retrieved Records.
3. If the Retrieved Records do NOT contain enough information to answer the question, reply with the exact sentence:
Not enough information in the available records"""


def _extract_content_keywords(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9\-_]{1,}", text.lower())
    return {t for t in tokens if t not in STOPWORDS and len(t) >= 3}


def _has_sufficient_support(
    question: str,
    hits: list[dict[str, Any]],
    min_similarity: float,
) -> bool:
    """Check both semantic score threshold and content keyword grounding."""
    if not hits:
        return False
    top_score = max(float(h.get("score", 0.0)) for h in hits)
    if top_score < min_similarity:
        return False

    q_keywords = _extract_content_keywords(question)
    if not q_keywords:
        return True

    combined_text = " ".join(
        f"{h.get('doc_title', '')} {h.get('chunk_text', '')}" for h in hits
    ).lower()
    entity_text = " ".join(
        f"{e.get('id', '')} {e.get('name', '')}"
        for h in hits
        for e in h.get("linked_entities", [])
    ).lower()
    corpus = f"{combined_text} {entity_text}"

    matched = {kw for kw in q_keywords if kw in corpus}
    # Require at least one strong content match (and >= 2 if question has >= 4 content terms)
    min_required = 2 if len(q_keywords) >= 4 else 1
    return len(matched) >= min_required


def _format_context_for_llm(hits: list[dict[str, Any]], mode: str) -> str:
    blocks: list[str] = []
    for h in hits:
        header = f"[{h['doc_id']} / {h['chunk_id']}] ({h.get('doc_type', 'Doc')}: {h.get('doc_title', '')}, score={h['score']:.3f})"
        lines = [header, h["chunk_text"]]
        if mode == "graphrag":
            if h.get("linked_entities"):
                ent_str = ", ".join(f"{e['name']} ({e['id']})" for e in h["linked_entities"][:6])
                lines.append(f"Connected Entities: {ent_str}")
            if h.get("related_incidents"):
                inc_str = ", ".join(
                    f"{i['id']} [{i['severity']}]: {i['title']}" for i in h["related_incidents"][:4]
                )
                lines.append(f"Related Incidents: {inc_str}")
            if h.get("active_contacts"):
                cnt_str = ", ".join(f"{c['name']} ({c['id']}, {c['role']})" for c in h["active_contacts"][:3])
                lines.append(f"Active Contacts: {cnt_str}")
        blocks.append("\n".join(lines))
    return "\n\n---\n\n".join(blocks)


def _synthesize_extractive_answer(
    question: str,
    hits: list[dict[str, Any]],
    mode: str,
    recommended_contact: Optional[dict[str, Any]],
) -> str:
    """Deterministic grounded answer builder when Gemini API key is absent or offline."""
    q_terms = _extract_content_keywords(question)
    best_sentences: list[str] = []
    seen: set[str] = set()

    for h in hits[:3]:
        cite = f"[{h['doc_id']} / {h['chunk_id']}]"
        raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", h["chunk_text"])
        scored_sents: list[tuple[int, str]] = []
        for s in raw_sentences:
            s_clean = s.strip().lstrip("#*- ").strip()
            if len(s_clean) < 20 or s_clean.startswith("**"):
                continue
            overlap = sum(1 for t in q_terms if t in s_clean.lower())
            scored_sents.append((overlap, s_clean))
        scored_sents.sort(key=lambda x: -x[0])
        for _, sent in scored_sents[:2]:
            if sent not in seen:
                seen.add(sent)
                best_sentences.append(f"{sent} {cite}")
            if len(best_sentences) >= 3:
                break
        if len(best_sentences) >= 3:
            break

    if not best_sentences:
        top = hits[0]
        best_sentences.append(f"{top['chunk_text'][:300].strip()} [{top['doc_id']} / {top['chunk_id']}]")

    answer = " ".join(best_sentences)
    if mode == "graphrag" and recommended_contact:
        answer += (
            f" Recommended active contact: {recommended_contact['name']} "
            f"({recommended_contact['id']}, {recommended_contact['role']})."
        )
    return answer


def _retrieve_via_neo4j_graphrag(
    db: Neo4jDatabase,
    query_vector: list[float],
    mode: Literal["graphrag", "vector"],
    top_k: int,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Retrieve chunks using neo4j-graphrag retrievers against live Neo4j Driver,
    or parameterized Cypher fallback for non-Driver test doubles.
    """
    has_real_driver = hasattr(db, "driver") and db._driver is not None
    # Check if db is a real Neo4jDatabase (has neo4j.Driver) vs InMemory test DB
    is_real_neo4j_db = isinstance(db, Neo4jDatabase)

    if is_real_neo4j_db:
        driver = db.driver
        if mode == "graphrag":
            retriever = VectorCypherRetriever(
                driver=driver,
                index_name=settings.vector_index_name,
                retrieval_query=GRAPHRAG_TRAVERSAL_TAIL,
                result_formatter=lambda rec: RetrieverResultItem(content=rec.data()),
                neo4j_database=settings.neo4j_database,
            )
            raw = retriever.search(query_vector=query_vector, top_k=top_k)
            return [item.content for item in raw.items if isinstance(item.content, dict)]
        else:
            retriever = VectorRetriever(
                driver=driver,
                index_name=settings.vector_index_name,
                return_properties=["id", "text", "chunk_index", "doc_id"],
                result_formatter=lambda rec: RetrieverResultItem(content=rec.data()),
                neo4j_database=settings.neo4j_database,
            )
            raw = retriever.search(query_vector=query_vector, top_k=top_k)
            hits: list[dict[str, Any]] = []
            for item in raw.items:
                data = item.content if isinstance(item.content, dict) else {}
                node_props = data.get("node", {})
                if node_props:
                    hits.append(
                        {
                            "chunk_id": node_props.get("id", ""),
                            "chunk_text": node_props.get("text", ""),
                            "chunk_index": node_props.get("chunk_index", 0),
                            "score": float(data.get("score", 0.0)),
                            "doc_id": node_props.get("doc_id", ""),
                            "doc_title": node_props.get("doc_id", ""),
                            "doc_type": "Document",
                        }
                    )
            return hits or db.run_query(
                VECTOR_ONLY_FALLBACK_CYPHER,
                {
                    "index_name": settings.vector_index_name,
                    "top_k": top_k,
                    "query_vector": query_vector,
                },
            )

    # Test / in-memory DB path using identical Cypher interface
    cypher = GRAPHRAG_FALLBACK_CYPHER if mode == "graphrag" else VECTOR_ONLY_FALLBACK_CYPHER
    return db.run_query(
        cypher,
        {
            "index_name": settings.vector_index_name,
            "top_k": top_k,
            "query_vector": query_vector,
        },
    )


def _pick_recommended_contact(hits: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Select the highest-frequency Active contact across retrieved graph paths."""
    counts: dict[str, int] = {}
    profiles: dict[str, dict[str, Any]] = {}
    for h in hits:
        for contact in h.get("active_contacts", []):
            if contact.get("status") != "Active":
                continue
            cid = contact["id"]
            counts[cid] = counts.get(cid, 0) + 1
            profiles[cid] = contact
    if not counts:
        return None
    best_id = sorted(counts.keys(), key=lambda cid: (-counts[cid], cid))[0]
    return profiles[best_id]


def _build_graph_paths(hits: list[dict[str, Any]]) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for h in hits:
        doc_id = h["doc_id"]
        chunk_id = h["chunk_id"]
        p1 = f"({chunk_id})<-[:HAS_CHUNK]-({doc_id})"
        if p1 not in seen:
            seen.add(p1)
            paths.append(p1)
        author = h.get("author")
        if author:
            p_auth = f"({author['id']}:{author['status']})-[:AUTHORED]->({doc_id})"
            if p_auth not in seen:
                seen.add(p_auth)
                paths.append(p_auth)
        for ent in h.get("linked_entities", [])[:4]:
            p_ent = f"({ent['id']}:{'/'.join(ent.get('labels', []))})-[:DOCUMENTED_IN|MENTIONS_SYSTEM]-({doc_id})"
            if p_ent not in seen:
                seen.add(p_ent)
                paths.append(p_ent)
        for inc in h.get("related_incidents", [])[:3]:
            p_inc = f"({inc['id']}:Incident)-[:AFFECTS]->(System)<-[:DOCUMENTED_IN]-({doc_id})"
            if p_inc not in seen:
                seen.add(p_inc)
                paths.append(p_inc)
    return paths


def answer_question(
    db: Neo4jDatabase,
    question: str,
    mode: Literal["graphrag", "vector"] = "graphrag",
    top_k: int = 4,
    embedder: Optional[EmbeddingGenerator] = None,
    llm_client: Any = None,
    settings: Optional[Settings] = None,
) -> dict[str, Any]:
    """Answer a question using GraphRAG or Vector-Only RAG with strict grounding & citations."""
    cfg = settings or get_settings()
    emb = embedder or get_embedder(dimensions=cfg.embedding_dimensions)

    query_vector = emb.embed_query(question)
    hits = _retrieve_via_neo4j_graphrag(
        db=db,
        query_vector=query_vector,
        mode=mode,
        top_k=top_k,
        settings=cfg,
    )

    if not _has_sufficient_support(question, hits, min_similarity=cfg.rag_min_similarity):
        return {
            "answer": NO_ANSWER_MESSAGE,
            "mode": mode,
            "grounded": False,
            "cited_sources": [],
            "graph_paths_used": [],
            "recommended_contact": None,
        }

    # Filter hits to meaningful chunks
    filtered_hits = [h for h in hits if float(h.get("score", 0.0)) >= cfg.rag_min_similarity * 0.6] or hits[:1]

    cited_sources = [
        {
            "doc_id": h["doc_id"],
            "doc_title": h.get("doc_title", ""),
            "doc_type": h.get("doc_type", ""),
            "chunk_id": h["chunk_id"],
            "score": round(float(h.get("score", 0.0)), 4),
            "excerpt": h["chunk_text"][:220],
        }
        for h in filtered_hits
    ]

    graph_paths_used = _build_graph_paths(filtered_hits) if mode == "graphrag" else []
    recommended_contact = _pick_recommended_contact(filtered_hits) if mode == "graphrag" else None

    # Use Gemini if client injected or GEMINI_API_KEY is configured; else grounded extractive synthesis
    active_llm = llm_client
    if active_llm is None and cfg.gemini_api_key and cfg.gemini_api_key != "your_gemini_api_key_here":
        try:
            from google import genai

            active_llm = genai.Client(api_key=cfg.gemini_api_key)
        except Exception as exc:
            logger.warning("Could not initialize Gemini chat client (%s); using extractive fallback.", exc)

    if active_llm is not None:
        context_str = _format_context_for_llm(filtered_hits, mode=mode)
        user_prompt = f"Question: {question}\n\nRetrieved Records:\n{context_str}"
        try:
            resp = active_llm.models.generate_content(
                model=cfg.gemini_chat_model,
                contents=user_prompt,
                config={
                    "system_instruction": CHAT_SYSTEM_PROMPT,
                    "temperature": 0.1,
                },
            )
            answer_text = (getattr(resp, "text", "") or "").strip()
        except Exception as exc:
            logger.warning("Gemini chat synthesis failed (%s); falling back to extractive synthesis.", exc)
            answer_text = _synthesize_extractive_answer(question, filtered_hits, mode, recommended_contact)
    else:
        answer_text = _synthesize_extractive_answer(question, filtered_hits, mode, recommended_contact)

    if not answer_text or NO_ANSWER_MESSAGE.lower() in answer_text.lower():
        return {
            "answer": NO_ANSWER_MESSAGE,
            "mode": mode,
            "grounded": False,
            "cited_sources": cited_sources,
            "graph_paths_used": graph_paths_used,
            "recommended_contact": None,
        }

    return {
        "answer": answer_text,
        "mode": mode,
        "grounded": True,
        "cited_sources": cited_sources,
        "graph_paths_used": graph_paths_used,
        "recommended_contact": recommended_contact,
    }
