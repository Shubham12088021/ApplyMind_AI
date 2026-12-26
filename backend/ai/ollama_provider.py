"""Ollama REST transport. Direct loopback HTTP has no proxies or redirects."""
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from http.client import HTTPConnection, HTTPException
from time import perf_counter
from urllib.parse import urlsplit

from .base_provider import BaseLLMProvider, Message, Reply
from .config import Settings
from .exceptions import InvalidResponse, LLMError


def parse(raw: bytes) -> dict:
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        raise InvalidResponse("Ollama returned invalid JSON.") from None
    if not isinstance(data, dict):
        raise InvalidResponse("Expected an object from Ollama.")
    return data


def failure(detail: str, status: int = 0) -> LLMError:
    detail = detail.lower()
    if status == 404 or "model" in detail and "not found" in detail:
        return LLMError("Model unavailable. Run ollama list and set OLLAMA_MODEL to an installed chat model.")
    if any(term in detail for term in ("memory", "resource", "runner", "allocation")):
        return LLMError("Ollama could not run the model. Close other apps or reduce LLM_CONTEXT_WINDOW.")
    return LLMError(f"Ollama generation failed (HTTP {status}). Check ollama ps and the Ollama server logs.")


class OllamaProvider(BaseLLMProvider):
    def __init__(self, settings: Settings):
        self.settings = settings
        self.url = urlsplit(settings.ollama_base_url)

    @contextmanager
    def _request(self, path: str, body: dict | None = None):
        conn = HTTPConnection(self.url.hostname, self.url.port or 80, timeout=self.settings.llm_timeout)
        try:
            payload = json.dumps(body).encode() if body is not None else None
            conn.request("POST" if payload is not None else "GET", path, body=payload,
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise failure(response.read(8192).decode(errors="replace"), response.status)
            yield response
        except TimeoutError:
            raise LLMError("Ollama timed out. Reduce output tokens or increase LLM_TIMEOUT.") from None
        except (OSError, HTTPException):
            raise LLMError("Ollama connection failed. Check ollama --version and start ollama serve.") from None
        finally:
            conn.close()

    def _json(self, path: str, body: dict | None = None) -> dict:
        with self._request(path, body) as response:
            data = parse(response.read())
        if "error" in data:
            raise failure(str(data["error"]))
        return data

    def check_connection(self) -> str:
        version = self._json("/api/version").get("version")
        if not isinstance(version, str) or not version.strip():
            raise InvalidResponse("Missing Ollama server version.")
        return version

    def list_models(self) -> list[str]:
        models = self._json("/api/tags").get("models")
        if not isinstance(models, list) or not all(isinstance(m, dict) and isinstance(m.get("name"), str) for m in models):
            raise InvalidResponse("Invalid Ollama model inventory.")
        return [m["name"] for m in models if not (m.get("remote_model") or m.get("remote_host"))]

    def _payload(self, messages: Sequence[Message], stream: bool) -> dict:
        if not messages or messages[-1].role != "user":
            raise LLMError("A chat request must end with a user message.")
        settings = self.settings
        # A loopback daemon can also proxy cloud models. Inspect before sending user text.
        info = self._json("/api/show", {"model": settings.ollama_model})
        if info.get("remote_model") or info.get("remote_host") or not info.get("model_info"):
            raise LLMError("Select an installed local model with local model metadata.")
        return {"model": settings.ollama_model, "messages": [asdict(m) for m in messages], "stream": stream,
                "options": {"temperature": settings.llm_temperature, "num_predict": settings.llm_max_tokens,
                            "num_ctx": settings.llm_context_window}}

    @staticmethod
    def _content(data: dict) -> str:
        if "error" in data:
            raise failure(str(data["error"]))
        msg = data.get("message")
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), str) or not isinstance(data.get("done"), bool):
            raise InvalidResponse("Invalid Ollama chat response.")
        return msg["content"]

    def chat(self, messages: Sequence[Message], *, schema: dict | None = None) -> Reply:
        start = perf_counter()
        payload = self._payload(messages, False)
        if schema is not None:
            payload["format"] = schema
        data = self._json("/api/chat", payload)
        content = self._content(data)
        if not content.strip() or not data["done"]:
            raise InvalidResponse("Empty or incomplete response from Ollama.")
        return Reply(content.strip(), perf_counter() - start, data.get("prompt_eval_count"), data.get("eval_count"))

    def stream_response(self, messages: Sequence[Message]) -> Iterator[str]:
        payload = self._payload(messages, True)
        has_text = False
        with self._request("/api/chat", payload) as response:
            for line in response:
                if not line.strip():
                    continue
                data = parse(line)
                content = self._content(data)
                has_text |= bool(content.strip())
                if content:
                    yield content
                if data["done"]:
                    if not has_text:
                        raise InvalidResponse("Empty stream from Ollama.")
                    return
        raise InvalidResponse("Ollama stream ended before the completion event.")
