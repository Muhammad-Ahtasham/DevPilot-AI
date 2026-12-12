"""Environment-based application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", ".env"), extra="ignore", populate_by_name=True
    )

    github_token: SecretStr | None = None
    github_api_url: str = "https://api.github.com"
    github_git_url: str = "https://github.com"
    github_timeout: float = Field(default=20.0, gt=0)
    github_max_retries: int = Field(default=3, ge=0, le=10)

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    ollama_temperature: float = Field(default=0.1, ge=0, le=2)
    ollama_context_window: int = Field(default=8192, ge=1024)
    ollama_timeout: float = Field(default=300.0, gt=0)

    database_url: str = (
        f"sqlite+aiosqlite:///{(PROJECT_ROOT / 'workspace' / 'devpilot.db').as_posix()}"
    )
    workspace_dir: Path = PROJECT_ROOT / "workspace"

    backend_host: str = "127.0.0.1"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    api_token: SecretStr | None = Field(default=None, validation_alias="DEVPILOT_API_TOKEN")
    allowed_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    rate_limit_per_minute: int = Field(default=600, ge=1)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    task_timeout: float = Field(default=1800.0, gt=0)
    max_concurrent_tasks: int = Field(default=2, ge=1)
    max_agent_iterations: int = Field(default=3, ge=1, le=10)
    approval_expiry_minutes: int = Field(default=60, ge=1)
    approval_secret: SecretStr | None = Field(
        default=None, validation_alias="DEVPILOT_APPROVAL_SECRET"
    )

    execution_backend: Literal["docker", "local", "disabled"] = "docker"
    execution_timeout: float = Field(default=300.0, gt=0)
    execution_docker_image: str = "devpilot-sandbox:latest"
    execution_memory_mb: int = Field(default=1024, ge=128)
    execution_cpus: float = Field(default=1.0, gt=0)

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("CORS_ORIGINS must list explicit origins, not '*'")
        return value

    @field_validator("github_api_url", "github_git_url", "ollama_base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
