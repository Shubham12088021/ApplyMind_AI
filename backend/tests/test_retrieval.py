"""Exercise the actual CPU model, tokenizer, SQLite services and FAISS."""
from types import SimpleNamespace
import io
from unittest.mock import Mock

import numpy as np
import pytest
from rich.console import Console
from sqlalchemy import select

from backend.ai.memory.conversation import Conversation
from backend.db.connection import build_engine
from backend.db.models import DocumentChunk, SearchIndex
from backend.retrieval import embeddings
from backend.retrieval.documents import chunks, clean
from backend.retrieval.service import SemanticSearch
from backend.retrieval.settings import RetrievalSettings, SOURCES
from backend.retrieval.vector_store import FaissStore
from backend.services import Tracker, create_user
from backend.ai.llm_service import LLMService
from backend.ai.config import Settings
from cli.ai_chat import run_chat
from cli.ui import UI


def owner(engine, name):
    uid = create_user(engine, dict(name=name, email=f"{name}@example.org", password="fixture-password")).id
    return Tracker(engine, uid)


@pytest.fixture
def tracker(database):
    return owner(database[0], "first")


def test_cpu_vectors_and_persistence():
    values = embeddings.embed_documents(["computer vision image detection","solar power forecasts","React websites"])
    assert values.shape == (3,384) and values.dtype == np.float32
    assert np.allclose(np.linalg.norm(values,axis=1),1)
    assert str(embeddings.load_model().device) == "cpu"
    store = FaissStore()
    store.add_vectors([1001,17,40], values)
    with pytest.raises(ValueError):
        store.add_vectors([17], values[:1])
    query = embeddings.embed_query("detecting objects in photos")
    hits = store.search_vectors(query,3)
    assert hits[0][0] == 1001
    assert abs(hits[0][1]-embeddings.cosine_similarity(values[0],query)) < 1e-5
    payload = store.save_index()
    reopened = FaissStore()
    reopened.load_index(payload)
    assert reopened.search_vectors(query,3) == hits
    reopened.remove_vectors([1001])
    reopened.update_vectors([17], values[:1])
    assert reopened.search_vectors(query,1)[0][0] == 17
    with pytest.raises(ValueError):
        reopened.update_vectors([1001], values[:1])
    reopened.rebuild_index([11],values[:1])
    assert reopened.ids.tolist() == [11]


def test_wordpiece_windows_and_sources():
    cfg = RetrievalSettings(chunk_size_tokens=16, chunk_overlap_tokens=4)
    raw = "<p>C++ C# .NET FastAPI &amp; Node.js</p><script>skip()</script>" + " ".join(f"sensor{n}" for n in range(70))
    app = SimpleNamespace(**dict.fromkeys(SOURCES))
    app.job_description = raw
    app.notes = raw
    parts = list(chunks(app,cfg))
    assert len(parts) > 6 and all(p.source == "job_description" for p in parts)
    assert all(0 < p.tokens <= 16 and p.original == raw[p.start:p.end] for p in parts)
    assert all(left.end > right.start for left,right in zip(parts,parts[1:]))
    assert "C++ C# .NET" in parts[0].text and "skip()" not in "".join(p.text for p in parts)
    assert clean("<p>Python</p><p>Python</p>")[0] == "Python"


def test_automatic_update_reuse_and_delete(tracker,monkeypatch):
    app = tracker.create_application(dict(company_name="Blue",job_role="Engineer",required_skills=["FastAPI"],
        job_description="Python backend development with PostgreSQL"))
    search = SemanticSearch(tracker)
    assert search.stats()["chunks"] == 2
    def records():
        with tracker._session() as db:
            return {r.source:(r.id,r.content_hash,r.embedding,r.chunk_metadata) for r in db.scalars(select(DocumentChunk))}
    original = records()
    with monkeypatch.context() as m:
        m.setattr(embeddings,"embed_documents",lambda *a,**kw: pytest.fail("Unchanged text embedded again"))
        tracker.update_application(app.id, {"company_name":"Renamed","notes":"FastAPI"})
        search.sync(rebuild=True)
    assert records()["required_skills"][:3] == original["required_skills"][:3]
    assert records()["required_skills"][3]["company_name"] == "Renamed"
    tracker.update_application(app.id,dict(job_description="Solar panel installation and rooftop photovoltaics"))
    assert records()["job_description"][1] != original["job_description"][1]
    hit = search.search("rooftop photovoltaics")[0]
    assert hit["application_id"] == app.id and hit["source"] == "job_description"
    tracker.delete_application(app.id,confirmed=True)
    assert search.stats()["chunks"] == 0 and not search.search("FastAPI")


def test_owner_restart_and_corruption(tracker):
    tracker.create_application({"company_name":"First","notes":"Kotlin and native Android mobile apps"})
    other = owner(tracker.engine,"second")
    other.create_application({"company_name":"Second","notes":"Kotlin and native Android mobile apps"})
    with tracker._session(write=True) as db:
        db.get(SearchIndex,tracker.user_id).payload = b"damaged"
    engine = build_engine()
    try:
        for account in (tracker,other):
            service = SemanticSearch(Tracker(engine,account.user_id))
            result = service.search("native Android")
            assert [r["company_name"] for r in result] == ["First" if account is tracker else "Second"]
            assert service.stats()["snapshot_bytes"] > 1000
    finally:
        engine.dispose()


def test_failure_retry_and_rollback(tracker,monkeypatch):
    service = SemanticSearch(tracker)
    with monkeypatch.context() as m:
        def fail(*args,**kwargs):
            raise RuntimeError("simulated CPU failure")
        m.setattr(embeddings,"embed_documents",fail)
        app = tracker.create_application({"company_name":"Retry","interview_feedback":"Interview covered SolidWorks CAD design."})
        assert tracker.get_application_by_id(app.id).company_name == "Retry"
        assert service.stats()["pending_applications"] == 1
    assert service.search("SolidWorks CAD")[0]["source"] == "interview_feedback"
    assert not service.stats()["pending_snapshot"]
    with pytest.raises(RuntimeError):
        with tracker.atomic() as scoped:
            scoped.update_application(app.id,dict(interview_feedback="Failed change"))
            raise RuntimeError
    assert "SolidWorks" in service.search("CAD design")[0]["excerpt"]


def test_semantic_order_and_memory(tracker):
    tracker.create_application({"company_name":"Copper","responsibilities":"Build Python FastAPI web services"})
    tracker.create_application({"company_name":"Iron","eligibility_criteria":"Strong experience building Python FastAPI web services"})
    conversation = Conversation(tracker)
    hits = conversation.handle("/semantic Python FastAPI web services")
    assert hits.action == "semantic_search" and len(hits.data) == 2
    assert conversation.handle("What is the second one's status?").application_id == hits.data[1]["application_id"]


def test_semantic_cli(tracker, monkeypatch):
    tracker.create_application({"company_name":"Copper","job_description":"Build Python FastAPI web services"})
    provider = Mock()
    provider.check_connection.return_value = "fixture"
    provider.list_models.return_value = []
    monkeypatch.setattr(LLMService, "local", lambda: LLMService(provider, Settings()))
    commands = iter(["/debug", "/index", "/reindex", "/index-stats", "/embedding Python", "/similarity Python",
                     "FastAPI", "/semantic Python FastAPI web services", "/exit"])
    monkeypatch.setattr("builtins.input", lambda: next(commands))
    buffer = io.StringIO()
    run_chat(UI(Console(file=buffer, width=160)), tracker)
    output = buffer.getvalue()
    for expected in ("Indexed 1 chunks", "384", "NumPy cosine", "FAISS inner product",
                     "Semantic results", "Copper", "job_description"):
        assert expected in output
    provider.chat.assert_not_called()
