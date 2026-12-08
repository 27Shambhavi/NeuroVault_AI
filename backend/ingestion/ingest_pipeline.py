"""Idempotent document ingestion pipeline: parse -> chunk -> embed -> Neo4j (+ optional Gemini extraction)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Optional

from backend.config import ROOT_DIR, Settings, get_settings
from backend.database import Neo4jDatabase
from backend.ingestion.document_parser import chunk_text, parse_document_file
from backend.ingestion.embedding_generator import EmbeddingGenerator, get_embedder
from backend.ingestion.entity_extractor import extract_and_merge_documents
from datasets.generate_docs import DOCS_DIR, generate_synthetic_documents

VECTOR_INDEX_CYPHER = """
CREATE VECTOR INDEX knowledge_chunk_embedding_idx IF NOT EXISTS
FOR (kc:KnowledgeChunk) ON (kc.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 384,
    `vector.similarity_function`: 'cosine'
  }
}
"""

UPSERT_DOCUMENT_CHUNKS_CYPHER = """
UNWIND $rows AS row
MERGE (doc:Document {id: row.doc_id})
ON CREATE SET doc.title = row.doc_title,
              doc.doc_type = row.doc_type,
              doc.created_at = "2026-01-01",
              doc.summary = row.doc_title
SET doc.file_path = row.file_path
MERGE (kc:KnowledgeChunk {id: row.chunk_id})
SET kc.text = row.text,
    kc.chunk_index = row.chunk_index,
    kc.char_count = row.char_count,
    kc.doc_id = row.doc_id,
    kc.embedding = row.embedding
MERGE (doc)-[:HAS_CHUNK]->(kc)
"""

CLEANUP_STALE_CHUNKS_CYPHER = """
MATCH (doc:Document {id: $doc_id})-[:HAS_CHUNK]->(kc:KnowledgeChunk)
WHERE kc.chunk_index >= $num_chunks
DETACH DELETE kc
"""


def ensure_vector_index(db: Neo4jDatabase) -> None:
    """Create the Neo4j vector index on KnowledgeChunk(embedding) if not present."""
    db.run_write(VECTOR_INDEX_CYPHER)


def ingest_documents(
    db: Neo4jDatabase,
    docs_dir: Path = DOCS_DIR,
    embedder: Optional[EmbeddingGenerator] = None,
    settings: Optional[Settings] = None,
    extract_entities: bool = False,
    gemini_client: Any = None,
    max_extract_docs: Optional[int] = None,
) -> dict[str, Any]:
    """Parse, chunk, embed, and idempotently MERGE all manifest documents into Neo4j."""
    cfg = settings or get_settings()
    manifest_path = docs_dir / "manifest.json"
    if not manifest_path.exists():
        generate_synthetic_documents(output_dir=docs_dir)

    manifest: list[dict[str, str]] = json.loads(manifest_path.read_text(encoding="utf-8"))
    emb = embedder or get_embedder(dimensions=cfg.embedding_dimensions)

    ensure_vector_index(db)

    total_chunks = 0
    docs_for_extraction: list[dict[str, str]] = []

    for entry in manifest:
        doc_id = entry["id"]
        rel_path = Path(entry["file_path"])
        candidate_in_docs_dir = docs_dir / rel_path.name
        if rel_path.is_absolute():
            abs_path = rel_path
        elif candidate_in_docs_dir.exists():
            abs_path = candidate_in_docs_dir
        else:
            abs_path = ROOT_DIR / rel_path
        if not abs_path.exists():
            continue

        text = parse_document_file(abs_path)
        chunks = chunk_text(
            text=text,
            doc_id=doc_id,
            chunk_size=cfg.chunk_size,
            chunk_overlap=cfg.chunk_overlap,
        )
        if not chunks:
            continue

        vectors = emb.embed_texts([c.text for c in chunks])
        rows = [
            {
                "doc_id": doc_id,
                "doc_title": entry["title"],
                "doc_type": entry["doc_type"],
                "file_path": entry["file_path"],
                "chunk_id": chunk.id,
                "chunk_index": chunk.chunk_index,
                "char_count": chunk.char_count,
                "text": chunk.text,
                "embedding": vec,
            }
            for chunk, vec in zip(chunks, vectors)
        ]

        db.run_write(UPSERT_DOCUMENT_CHUNKS_CYPHER, {"rows": rows})
        db.run_write(
            CLEANUP_STALE_CHUNKS_CYPHER,
            {"doc_id": doc_id, "num_chunks": len(chunks)},
        )
        total_chunks += len(chunks)
        docs_for_extraction.append({"id": doc_id, "content": text})

    extraction_summary: dict[str, Any] = {"skipped": True}
    if extract_entities and docs_for_extraction:
        extraction_summary = extract_and_merge_documents(
            db=db,
            docs=docs_for_extraction,
            gemini_client=gemini_client,
            settings=cfg,
            max_docs=max_extract_docs,
        )

    return {
        "documents_processed": len(docs_for_extraction),
        "chunks_upserted": total_chunks,
        "embedder_backend": emb.backend_name,
        "entity_extraction": extraction_summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest synthetic documents into Neo4j GraphRAG store")
    parser.add_argument(
        "--extract-entities",
        action="store_true",
        help="Run cached/rate-limited Gemini entity extraction into the graph",
    )
    parser.add_argument(
        "--max-extract-docs",
        type=int,
        default=None,
        help="Maximum uncached documents to send to Gemini in this run",
    )
    args = parser.parse_args()

    db = Neo4jDatabase()
    try:
        db.verify_connectivity()
        summary = ingest_documents(
            db=db,
            extract_entities=args.extract_entities,
            max_extract_docs=args.max_extract_docs,
        )
        print(json.dumps(summary, indent=2))
        return 0
    except Exception as exc:
        print(f"Ingestion failed: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
