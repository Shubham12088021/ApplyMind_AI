from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from .exceptions import InvalidResponse, LLMError
from .prompts import SYSTEM_PROMPT

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str

    def __post_init__(self):
        if self.role not in ("system", "user", "assistant") or not isinstance(self.content, str) or not self.content.strip():
            raise LLMError("Enter a nonempty chat message with a valid role.")


@dataclass(frozen=True)
class Reply:
    text: str
    seconds: float
    input_tokens: int | None
    output_tokens: int | None


class BaseLLMProvider(ABC):
    @abstractmethod
    def check_connection(self) -> str:
        """Return server version or raise LLMError."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """Return available local model names."""

    @abstractmethod
    def chat(self, messages: Sequence[Message], *, schema: dict | None = None) -> Reply:
        """Generate a complete response."""

    @abstractmethod
    def stream_response(self, messages: Sequence[Message]) -> Iterator[str]:
        """Yield text fragments until generation completes."""

    def generate_response(self, prompt: str, system: str = SYSTEM_PROMPT) -> Reply:
        return self.chat([Message("system", system), Message("user", prompt)])

    def generate_structured_response(self, prompt: str, model: type[T], system: str = SYSTEM_PROMPT) -> T:
        reply = self.chat([Message("system", system), Message("user", prompt)], schema=model.model_json_schema())
        try:
            return model.model_validate_json(reply.text, strict=True)
        except ValidationError:
            raise InvalidResponse("Model output did not match the requested JSON schema.") from None
