"""Environment-based application configuration."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Application
    app_name: str = "Scientific Research Copilot"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = False
    api_prefix: str = "/api/v1"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    # Shared access password. Unset/empty = no authentication (local development and tests).
    app_password: SecretStr | None = None
    auth_session_days: int = 30

    # Infrastructure
    database_url: str = "postgresql+asyncpg://copilot:copilot@localhost:5434/copilot"
    redis_url: str = "redis://localhost:6380/0"

    # Storage / uploads
    storage_dir: str = "./storage"
    max_upload_mb: int = 25
    pdf_download_timeout_s: float = 60.0

    # Publication providers
    openalex_base_url: str = "https://api.openalex.org"
    openalex_mailto: str | None = None
    # Free key from https://openalex.org/rest-api - anonymous search can be rate-limited under load.
    openalex_api_key: str | None = None
    semantic_scholar_base_url: str = "https://api.semanticscholar.org/graph/v1"
    semantic_scholar_api_key: str | None = None
    http_timeout_s: float = 20.0
    http_max_retries: int = 3

    # Embeddings: the vector column dimensionality is fixed by the migration.
    embedding_provider: Literal["sentence-transformers", "hash"] = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    embedding_batch_size: int = 32

    # Reranker (optional cross-encoder)
    reranker_enabled: bool = False
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # Chunking
    chunk_size_tokens: int = 350
    chunk_overlap_tokens: int = 60

    # Retrieval
    retrieval_candidates: int = 40
    hybrid_semantic_weight: float = 0.6
    rrf_k: int = 60
    # Below this max cosine similarity the system answers "insufficient evidence".
    min_evidence_similarity: float = 0.2

    # LLM
    llm_provider: Literal["none", "anthropic", "openai-compatible"] = "none"
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = 4096
    llm_timeout_s: float = 120.0
    anthropic_api_key: str | None = None
    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: str | None = None
    # "auto": max_completion_tokens for api.openai.com (newer OpenAI models reject max_tokens),
    # max_tokens for other OpenAI-compatible servers (Ollama, vLLM, ...).
    openai_compatible_token_param: Literal["auto", "max_tokens", "max_completion_tokens"] = "auto"
    # USD per 1M tokens, used only for *estimated* cost metrics.
    llm_input_price_per_mtok: float = 4.0
    llm_output_price_per_mtok: float = 20.0

    # Context optimization defaults
    default_context_budget: int = 2000
    default_strategy: str = "sa_bcrag"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip().startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def auth_enabled(self) -> bool:
        return bool(self.app_password and self.app_password.get_secret_value())

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "anthropic":
            return bool(self.anthropic_api_key)
        if self.llm_provider == "openai-compatible":
            return bool(self.openai_compatible_base_url)
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()
