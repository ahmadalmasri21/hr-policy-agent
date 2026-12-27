"""Settings, read from environment variables and .env.

Everything else imports `get_settings()` instead of calling os.getenv, so there is
one place that knows the variable names and their defaults.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8",
        # .env also holds the seed script's variables (POSTGRES_PASSWORD, ...)
        extra="ignore",
    )

    # LLM
    anthropic_api_key: SecretStr | None = None   # None -> SDK falls back to `ant auth login`
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = 16000
    llm_max_steps: int = Field(default=8, ge=1, le=20)
    llm_refusal_fallback: bool = True
    judge_model: str = "claude-sonnet-5-6"   # grades the evals, better not the model being graded

    # Database. Questions are answered as ghaf_agent_ro (read-only). ghaf_actions is
    # only used to save a request or ticket the employee has confirmed. database_url is
    # the owner, for loading the documents, and no agent uses it.
    agent_database_url: str = "postgresql://ghaf_agent_ro@localhost:5432/ghaf_hr"
    actions_database_url: str = "postgresql://ghaf_actions@localhost:5432/ghaf_hr"
    database_url: str = "postgresql://ghaf_admin@localhost:5432/ghaf_hr"

    # Embeddings run on this machine. Changing the model means a new vector size in
    # db/documents.sql and running the ingest again.
    embedding_model: str = "google/embeddinggemma-300m"
    embedding_dim: int = 768
    model_cache_dir: Path = Path.home() / ".cache" / "fastembed"

    # Signs the API's tokens. The CLI doesn't need it.
    api_secret: SecretStr | None = None
    demo_login: bool = False   # lets anyone pick an employee, see api/demo.py

    # Used by the CLI when --as isn't given. The API takes it from the token.
    default_employee_id: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
