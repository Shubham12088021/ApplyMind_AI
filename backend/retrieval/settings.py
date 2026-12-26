import os

from dotenv import dotenv_values
from pydantic import BaseModel, Field, ValidationError, model_validator
from backend.db.connection import ROOT
from backend.errors import InvalidInput

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
CLOUD_MODEL = "@cf/baai/bge-small-en-v1.5"

def cloud_enabled():
    return os.environ.get("EMBEDDING_PROVIDER", dotenv_values(ROOT / ".env").get("EMBEDDING_PROVIDER", "local")) == "cloudflare"

def model_name():
    return CLOUD_MODEL if cloud_enabled() else MODEL

def embedding_revision():
    return "cloudflare-bge-small-en-v1.5-v1" if cloud_enabled() else REVISION
SOURCES = ("job_description", "required_skills", "interview_feedback", "responsibilities", "eligibility_criteria", "notes")


class RetrievalSettings(BaseModel):
    chunk_size_tokens: int = Field(default=180, ge=4, le=4096)
    chunk_overlap_tokens: int = Field(default=30, ge=0)
    embedding_batch_size: int = Field(default=8, ge=1, le=64)
    semantic_top_k: int = Field(default=5, ge=1, le=100)
    semantic_min_score: float = Field(default=0.42, ge=-1, le=1)

    @model_validator(mode="after")
    def valid_overlap(self):
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("Overlap must be smaller than chunk size")
        return self

    @classmethod
    def load(cls):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}
        try:
            return cls(**{key:env[key.upper()] for key in cls.model_fields if key.upper() in env})
        except ValidationError as exc:
            raise InvalidInput("Check the semantic search settings in .env, including chunk size and overlap.") from exc

    @property
    def signature(self):
        return f"{model_name()}@{embedding_revision()}:v1:{self.chunk_size_tokens}:{self.chunk_overlap_tokens}"
