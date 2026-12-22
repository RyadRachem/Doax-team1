from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AGENTIC_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=AGENTIC_DIR / ".env", extra="ignore")

    # "groq", or "openai_compatible" for any service using the OpenAI API format (a gateway, OpenAI, DeepSeek...)
    llm_provider: Literal["groq", "openai_compatible"] = "groq"
    llm_api_key: str = ""   # if empty, GROQ_API_KEY is used
    llm_base_url: str = ""  # required for openai_compatible, e.g. https://example.com/v1
    llm_model: str = ""     # if empty, GROQ_MODEL is used

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.2
    llm_max_retries: int = 3
    llm_timeout_seconds: float = 30

    sqlite_path: str = "data/agentic.db"

    backend_mode: Literal["mock", "http"] = "mock"
    backend_base_url: str = "http://localhost:8000"

    # Orchestration: "agents" = supervisor + specialist agents (code planner as fallback); "code" = code planner only
    orchestrator_mode: Literal["agents", "code"] = "agents"

    # CV search for the interview kits: "mock" = CV summary only, "hybrid" = Fadoua's RAG index (needs both paths)
    rag_mode: Literal["mock", "hybrid"] = "mock"
    rag_chroma_path: str = ""  # Chroma folder of the linked index, e.g. data/rag/chroma
    rag_index_path: str = ""   # SQLite file written by sync_linked next to it

    # Recruiter CV evidence search (guarded API + live indexing of the backend's CVs). Empty = disabled.
    # Folder of its own linked index, e.g. data/live-cv; needs the local E5 model (scripts.download_embeddings).
    cv_search_root: str = ""

    max_questions: int = 6
    default_language: str = "fr"

    @property
    def api_key(self) -> str:
        return self.llm_api_key or self.groq_api_key

    @property
    def model_name(self) -> str:
        return self.llm_model or self.groq_model

    @field_validator("sqlite_path", "rag_chroma_path", "rag_index_path", "cv_search_root")
    @classmethod
    def _inside_agentic_dir(cls, value: str) -> str:
        """A relative path means relative to agentic/, wherever the app is started from."""
        if not value or value == ":memory:" or Path(value).is_absolute():
            return value
        return str(AGENTIC_DIR / value)


@lru_cache
def get_settings() -> Settings:
    return Settings()
