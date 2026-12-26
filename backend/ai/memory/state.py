import re
from uuid import uuid4

from pydantic import BaseModel, Field


class Reference(BaseModel):
    id: int
    identity: str


class State(BaseModel):
    generation: str = Field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    floor: int = 0
    summarized: int = 0
    active: Reference | None = None
    previous: Reference | None = None
    ordered: list[Reference] = Field(default_factory=list)
    last_intent: str | None = None
    last_requested_field: str | None = None
    company_count_filters: dict[str, str] | None = None
    listed_companies: list[str] = Field(default_factory=list)
    listed_company_dates: dict[str, str] = Field(default_factory=dict)


# Omit whole turns for credential-shaped input, including labels with freeform values.
SENSITIVE = re.compile(r"password|passphrase|passwd|api[ _-]?key|access[ _-]?token|refresh[ _-]?token|"
                       r"auth(?:entication)?[ _-]?token|authorization|bearer\s+|client[ _-]?secret|"
                       r"\b(?:secret|token|pwd)\s*(?:is\b|[:=])|private key|पासवर्ड|"
                       r"(?:sk-|gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_-]{8,}|"
                       r"eyJ[\w-]+\.[\w-]+\.[\w-]+|://[^\s/]+:[^\s/]+@|"
                       r"(?<!\w)[A-Za-z0-9_+/=-]{40,}(?!\w)", re.I)


def safe(text: str) -> str:
    return "[Credential-like content omitted]" if SENSITIVE.search(text) else text
