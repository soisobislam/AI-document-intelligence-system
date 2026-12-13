"""Application settings, loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastructure
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/docintel"
    redis_url: str = "redis://localhost:6379/0"
    # "rq" = background worker via Redis, "sync" = process inline (tests / local debugging)
    queue_mode: Literal["rq", "sync"] = "rq"
    job_timeout_seconds: int = 3600

    # Uploads
    upload_dir: Path = Path("/data/uploads")
    max_upload_mb: int = 50
    max_files_per_request: int = 50

    # OCR
    ocr_dpi: int = 300
    ocr_workers: int = 4
    ocr_language: str = "eng"
    min_text_chars_per_page: int = 25  # below this a PDF page is treated as scanned

    # LLM extraction
    llm_provider: Literal["gemini", "ollama", "none"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    ollama_url: str = "http://ollama:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_max_input_chars: int = 30_000

    # Embeddings / semantic search
    embedding_provider: Literal["sentence-transformers", "hash"] = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    chunk_size_chars: int = 1000
    chunk_overlap_chars: int = 150

    # Validation
    amount_tolerance: float = 0.02
    review_confidence_threshold: float = 0.6

    # Security / API
    api_key: str = ""  # when set, every /api request needs header X-API-Key
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
