from collections import deque

from .base_provider import BaseLLMProvider, Message, Reply
from .config import Settings
from .exceptions import LLMError
from .ollama_provider import OllamaProvider
from .prompts import SYSTEM_PROMPT


class LLMService:
    """One transient conversation. Only completed turns enter its history."""
    def __init__(self, provider: BaseLLMProvider, settings: Settings):
        self.provider = provider
        self.settings = settings
        self.history: deque[tuple[Message, Message]] = deque(maxlen=4)

    @classmethod
    def local(cls):
        settings = Settings.load()
        if settings.llm_provider == "groq":
            from .groq_provider import GroqProvider
            return cls(GroqProvider(settings), settings)
        return cls(OllamaProvider(settings), settings)

    def clear(self):
        self.history.clear()

    def ask(self, prompt: str) -> Reply:
        current = Message("user", prompt)
        system = Message("system", SYSTEM_PROMPT)
        # Conservative character budget independent of the installed tokenizer.
        # num_ctx enforces the actual token limit in Ollama.
        available = 3 * (self.settings.llm_context_window - self.settings.llm_max_tokens)
        available -= len(system.content) + len(current.content)
        if available < 0:
            raise LLMError("Message exceeds the chat budget. Shorten it or increase LLM_CONTEXT_WINDOW.")
        prior = []
        for pair in reversed(self.history):
            available -= sum(len(m.content) for m in pair)
            if available < 0:
                break
            prior[:0] = pair
        reply = self.provider.chat([system, *prior, current])
        self.history.append((current, Message("assistant", reply.text)))
        return reply
