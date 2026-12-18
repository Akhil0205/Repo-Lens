"""All settings in one place, read from environment variables / backend/.env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://repolens:repolens@localhost:5432/repolens"

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = ""

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    rerank_enabled: bool = True
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    candidates_per_retriever: int = 30
    final_top_k: int = 8

    data_dir: str = "./data"
    max_file_bytes: int = 200_000
    max_files: int = 5_000
    # Indexing a folder on the server's disk is handy locally but unsafe on a
    # public deployment. Set ALLOW_LOCAL_PATHS=false when you deploy.
    allow_local_paths: bool = True
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
