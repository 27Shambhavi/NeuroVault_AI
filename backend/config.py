"""Application configuration loaded exclusively from environment variables / .env.

Never hardcode database credentials or API keys in source code.
"""

from functools import lru_cache
from pathlib import Path
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Centralized settings for NeuroVault AI."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Neo4j connection settings (populated by user in .env)
    neo4j_uri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_username: str = Field(default="neo4j", alias="NEO4J_USERNAME")
    neo4j_password: str = Field(default="", alias="NEO4J_PASSWORD")
    neo4j_database: str = Field(default="neo4j", alias="NEO4J_DATABASE")

    # Gemini API key (Phase 4+)
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")

    # JWT settings (Phase 6) - accepts JWT_SECRET or JWT_SECRET_KEY from .env
    jwt_secret_key: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_SECRET", "JWT_SECRET_KEY"),
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=60, alias="JWT_EXPIRE_MINUTES")

    # Configurable Knowledge Risk Score (KRS) weights (Phase 3)
    krs_weight_dependency: float = 0.30
    krs_weight_unique_knowledge: float = 0.25
    krs_weight_backup_shortage: float = 0.20
    krs_weight_documentation_gaps: float = 0.15
    krs_weight_transfer_deficit: float = 0.10

    # Configurable KRS Risk Level thresholds (Phase 3)
    risk_threshold_critical: float = 75.0
    risk_threshold_high: float = 50.0
    risk_threshold_medium: float = 25.0

    # Configurable Successor Ranking weights (Phase 3)
    successor_weight_skill: float = 0.35
    successor_weight_project: float = 0.25
    successor_weight_domain: float = 0.15
    successor_weight_experience: float = 0.10
    successor_weight_availability: float = 0.10
    successor_weight_transfer: float = 0.05

    # Document ingestion, embeddings & GraphRAG settings (Phase 4)
    chunk_size: int = 500
    chunk_overlap: int = 100
    embedding_dimensions: int = 384
    vector_index_name: str = "knowledge_chunk_embedding_idx"
    gemini_extraction_model: str = "gemini-3.5-flash-lite"
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    extraction_max_docs: int = 6
    extraction_delay_seconds: float = 1.5
    rag_min_similarity: float = 0.25


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
