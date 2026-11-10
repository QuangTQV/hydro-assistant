"""Runtime configuration. Every endpoint, credential and limit comes from the environment."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HYDRO_", env_file=".env", extra="ignore")

    tenant_id: str = "default"

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "knowledge_chunks"

    llm_base_url: str = "http://127.0.0.1:4000/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_answer_model: str = "answer"
    llm_timeout_seconds: float = Field(default=50.0, gt=0)

    embedding_base_url: str = "http://127.0.0.1:4000/v1"
    embedding_api_key: SecretStr = SecretStr("")
    embedding_model: str = "bge-m3"
    embedding_dimension: int = Field(default=1024, gt=0)
    embedding_batch_size: int = Field(default=32, gt=0)

    oidc_issuer: str = "http://127.0.0.1:8080/realms/hydro"
    oidc_audience: str = "hydro-api"

    # Role name -> document groups that role may read. Applied inside the search query.
    role_groups: dict[str, list[str]] = Field(default_factory=dict)

    chunk_max_chars: int = Field(default=1800, ge=200)
    chunk_overlap_chars: int = Field(default=200, ge=0)
    retrieval_limit: int = Field(default=8, ge=1, le=40)
    retrieval_prefetch: int = Field(default=40, ge=1, le=200)
    question_max_chars: int = Field(default=2000, ge=10)


@lru_cache
def get_settings() -> Settings:
    return Settings()
