import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator, model_validator

from .exceptions import LLMError


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)
    llm_provider: Literal["ollama", "groq"] = "ollama"
    groq_api_key: SecretStr | None = None
    groq_model: str = "qwen/qwen3.8-27b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = Field(default="qwen2.5:3b-instruct", min_length=1, max_length=200, pattern=r"^[\w./:-]+$")
    llm_temperature: float = Field(default=0.1, ge=0, le=2, allow_inf_nan=False)
    llm_max_tokens: int = Field(default=512, gt=0, le=4096)
    llm_context_window: int = Field(default=2048, ge=512, le=8192)
    llm_timeout: float = Field(default=180, gt=0, le=1800, allow_inf_nan=False)
    memory_enabled: bool = True
    memory_window_size: int = Field(default=8, ge=2, le=64)
    memory_summarization_enabled: bool = True
    memory_summary_threshold: int = Field(default=20, ge=2, le=1000)
    memory_context_token_limit: int = Field(default=1200, ge=32, le=8192)
    pending_action_timeout: int = Field(default=300, ge=1, le=3600)
    memory_retention_days: int = Field(default=0, ge=0, le=36500)

    @field_validator("ollama_base_url")
    @classmethod
    def local_url(cls, value):
        url = urlsplit(value)
        if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or
                url.username is not None or url.password is not None or url.path not in {"", "/"} or
                url.query or url.fragment or url.port == 0):
            raise ValueError("Use a local HTTP loopback address")
        return value.rstrip("/")

    @model_validator(mode="after")
    def check_budget(self):
        if self.llm_provider == "groq" and not (self.groq_api_key and self.groq_api_key.get_secret_value()):
            raise ValueError("GROQ_API_KEY is required for Groq")
        if self.llm_max_tokens >= self.llm_context_window:
            raise ValueError("LLM_MAX_TOKENS must be smaller than LLM_CONTEXT_WINDOW")
        return self

    @classmethod
    def load(cls, *, memory_only=False):
        env = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
        values = {**env, **os.environ}
        try:
            fields = [k for k in cls.model_fields if k.startswith("memory_") or k == "pending_action_timeout"] if memory_only else cls.model_fields
            return cls(**{k: values[k.upper()] for k in fields if k.upper() in values})
        except ValidationError as exc:
            error = exc.errors(include_input=False)[0]
            raise LLMError(f"Check AI configuration in .env: {error['loc']} {error['msg']}") from None
