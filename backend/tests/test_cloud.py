"""Cloud provider contract tests without real credentials or quota consumption."""
from unittest.mock import Mock

import numpy as np
from backend.ai.base_provider import Message
from backend.ai.config import Settings
from backend.ai.groq_provider import GroqProvider
from backend.retrieval import embeddings
from backend.retrieval.settings import RetrievalSettings


def test_groq_schema_payload(monkeypatch):
    response = Mock()
    response.json.return_value = {"choices":[{"message":{"content":"{}"}}],
                                  "usage":{"prompt_tokens":5,"completion_tokens":2}}
    request = Mock(return_value=response)
    monkeypatch.setattr("httpx.request",request)
    provider=GroqProvider(Settings(llm_provider="groq",groq_api_key="test-only"))
    reply=provider.chat([Message("user","Return JSON")],schema={"type":"object"})
    assert reply.text=="{}"
    assert request.call_args.kwargs["json"]["response_format"]["type"]=="json_schema"


def test_cloud_embeddings(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER","cloudflare")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID","fixture-account")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN","fixture-token")
    response=Mock()
    response.json.return_value={"result":{"data":[[2.0]*384]}}
    monkeypatch.setattr("httpx.post",Mock(return_value=response))
    matrix=embeddings.embed_documents(["test"])
    assert matrix.shape==(1,384)
    assert np.allclose(np.linalg.norm(matrix,axis=1),1)
    assert "cloudflare" in RetrievalSettings().signature
