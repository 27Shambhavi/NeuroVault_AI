// =============================================================================
// NeuroVault AI - Neo4j Vector Index for KnowledgeChunk Embeddings
// Dimensions: 384 (matches all-MiniLM-L6-v2 and local/Gemini 384-d embeddings)
// =============================================================================

CREATE VECTOR INDEX knowledge_chunk_embedding_idx IF NOT EXISTS
FOR (kc:KnowledgeChunk) ON (kc.embedding)
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 384,
    `vector.similarity_function`: 'cosine'
  }
};
