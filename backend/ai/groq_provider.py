"""Groq's hosted chat API using the same provider contract as Ollama."""
import json
from dataclasses import asdict
from time import perf_counter

import httpx

from .base_provider import BaseLLMProvider, Reply
from .exceptions import LLMError


class GroqProvider(BaseLLMProvider):
    def __init__(self, settings):
        self.settings = settings

    def _request(self, method, path, **kwargs):
        try:
            response = httpx.request(method, "https://api.groq.com/openai/v1/" + path,
                headers={"Authorization": "Bearer " + self.settings.groq_api_key.get_secret_value()},
                timeout=self.settings.llm_timeout, **kwargs)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError("Groq is unavailable or its free quota is exhausted.") from None

    def list_models(self):
        return [item["id"] for item in self._request("GET", "models")["data"]]

    def check_connection(self):
        if self.settings.groq_model not in self.list_models():
            raise LLMError("Configured Groq model is unavailable.")
        return "Groq"

    def chat(self, messages, *, schema=None):
        started = perf_counter()
        body = {"model": self.settings.groq_model, "messages": [asdict(m) for m in messages],
                "temperature": self.settings.llm_temperature, "max_completion_tokens": self.settings.llm_max_tokens}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "interpretation", "strict": False, "schema": schema}}
        if self.settings.groq_model.startswith("qwen/"):
            body["reasoning_effort"] = "none"
        result = self._request("POST", "chat/completions", json=body)
        try:
            text = result["choices"][0]["message"]["content"]
            usage = result.get("usage", {})
            if not text:
                raise ValueError
            return Reply(text, perf_counter()-started, usage.get("prompt_tokens"), usage.get("completion_tokens"))
        except (KeyError, IndexError, TypeError, ValueError):
            raise LLMError("Groq returned an incomplete response.") from None

    def stream_response(self, messages):
        yield self.chat(messages).text
