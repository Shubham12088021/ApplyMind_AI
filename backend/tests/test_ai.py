"""Mocked Ollama transport and terminal checks. No running model is required."""
import io
import json
from unittest.mock import Mock

import pytest
from pydantic import BaseModel, ValidationError
from rich.console import Console

from backend.ai.base_provider import Message, Reply
from backend.ai.config import Settings
from backend.ai.exceptions import InvalidResponse, LLMError
from backend.ai.llm_service import LLMService
from backend.ai.ollama_provider import OllamaProvider
from backend.ai.prompts import SYSTEM_PROMPT
from cli.ai_chat import run_chat
from cli.ui import UI


def wire(monkeypatch, *responses):
    """Script HTTP status and response bytes while exercising the real JSON client."""
    requests = []
    queue = iter(responses)

    class Connection:
        def __init__(self, host, port, timeout):
            assert host == "localhost" and port == 11434 and timeout == 180

        def request(self, method, path, body, headers):
            requests.append((path, json.loads(body) if body else None))

        def getresponse(self):
            item = next(queue)
            if isinstance(item, Exception):
                raise item
            status, body = item
            response = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
            response.status = status
            return response

        def close(self):
            pass

    monkeypatch.setattr("backend.ai.ollama_provider.HTTPConnection", Connection)
    return requests


LOCAL = (200, {"model_info": {"general.architecture": "qwen2"}})


def answer(text, done=True):
    return {"message": {"role": "assistant", "content": text}, "done": done, "prompt_eval_count": 8, "eval_count": 5}


def test_inventory(monkeypatch):
    wire(monkeypatch, (200, {"version": "1.0"}), (200, {"models": [{"name": "local"}, {"name": "remote", "remote_host": "cloud"}]}))
    provider = OllamaProvider(Settings())
    assert provider.check_connection() == "1.0"
    assert provider.list_models() == ["local"]


@pytest.mark.parametrize("prompt,expected", [
    ("What is an internship?", "A temporary learning role."),
    ("इंटर्नशिप क्या है?", "काम सीखने का अवसर।"),
    ("Internship kya hai?", "Kaam seekhne ka mauka."),
])
def test_generate_languages_and_options(monkeypatch, prompt, expected):
    requests = wire(monkeypatch, LOCAL, (200, answer(expected)))
    clock = iter([10.0, 12.5])
    monkeypatch.setattr("backend.ai.ollama_provider.perf_counter", lambda: next(clock))
    reply = OllamaProvider(Settings(llm_max_tokens=100)).generate_response(prompt)
    assert reply == Reply(expected, 2.5, 8, 5)
    path, body = requests[-1]
    assert path == "/api/chat" and body["options"] == {"temperature": .1, "num_ctx": 2048, "num_predict": 100}
    assert body["messages"] == [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]


class Example(BaseModel):
    count: int


@pytest.mark.parametrize("content,valid", [('{"count":2}', True), ("bad", False), ('{"count":"wrong"}', False)])
def test_structured(monkeypatch, content, valid):
    requests = wire(monkeypatch, LOCAL, (200, answer(content)))
    provider = OllamaProvider(Settings())
    if valid:
        assert provider.generate_structured_response("Return a count", Example).count == 2
    else:
        with pytest.raises(InvalidResponse):
            provider.generate_structured_response("Return a count", Example)
    assert requests[-1][1]["format"] == Example.model_json_schema()


def test_stream(monkeypatch):
    chunks = [answer("Hel", False), answer("lo", False), answer("", True)]
    wire(monkeypatch, LOCAL, (200, "\n".join(map(json.dumps, chunks)).encode()))
    assert list(OllamaProvider(Settings()).stream_response([Message("user", "Hi")])) == ["Hel", "lo"]


def test_interrupted_stream(monkeypatch):
    wire(monkeypatch, LOCAL, (200, json.dumps(answer("part", False)).encode()))
    with pytest.raises(InvalidResponse, match="completion"):
        list(OllamaProvider(Settings()).stream_response([Message("user", "Hi")]))


@pytest.mark.parametrize("responses,match", [
    ([(404, {})], "Model unavailable"), ([TimeoutError()], "timed out"),
    ([ConnectionRefusedError()], "connection failed"), ([LOCAL, (200, answer(""))], "Empty"),
    ([LOCAL, (500, {"error": "not enough memory"})], "could not run"),
    ([LOCAL, (200, b"broken")], "invalid JSON"),
    ([(200, {"remote_model": "remote", "model_info": {"type":"proxy"}})], "local model"),
])
def test_failures(monkeypatch, responses, match):
    wire(monkeypatch, *responses)
    with pytest.raises(LLMError, match=match):
        OllamaProvider(Settings()).generate_response("Test")


@pytest.mark.parametrize("kwargs", [{"ollama_base_url":"https://example.org"}, {"llm_max_tokens":2048},
                                    {"llm_timeout":0}, {"llm_temperature":-1}, {"llm_provider":"cloud"}])
def test_configuration(kwargs):
    with pytest.raises(ValidationError):
        Settings(**kwargs)


def test_conversation_bounds_and_empty_input():
    provider = Mock()
    provider.chat.return_value = Reply("hello", .2, None, None)
    service = LLMService(provider, Settings())
    with pytest.raises(LLMError):
        service.ask(" ")
    provider.chat.assert_not_called()
    for i in range(8):
        service.ask(str(i))
    assert len(service.history) == 4 and len(provider.chat.call_args.args[0]) <= 10
    service.clear()
    assert not service.history


def test_cli_commands_and_recovery(monkeypatch):
    provider = Mock()
    provider.check_connection.side_effect = [LLMError("offline"), "1.0"]
    provider.list_models.return_value = ["qwen2.5:3b"]
    provider.chat.return_value = Reply("I can help with interviews.", 1.23, 8, 5)
    service = LLMService(provider, Settings(ollama_model="qwen2.5:3b"))
    monkeypatch.setattr(LLMService, "local", lambda: service)
    keys = iter(["/help", "/status", "/model", "Hello", "/clear", "/exit"])
    monkeypatch.setattr("builtins.input", lambda: next(keys))
    output = io.StringIO()
    run_chat(UI(Console(file=output, width=160)))
    for expected in ("offline", "Connected", "qwen2.5:3b", "interviews", "1.23s", "Conversation cleared"):
        assert expected in output.getvalue()
    assert not service.history
