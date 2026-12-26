"""Measure real offline CPU retrieval against a fixed, manually labeled corpus."""
import argparse
import json
import os
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

from alembic import command
from alembic.config import Config
import numpy as np
from sqlalchemy.engine import URL

from backend.db.connection import ROOT, build_engine
from backend.retrieval import embeddings
from backend.retrieval.service import SemanticSearch
from backend.retrieval.vector_store import FaissStore
from backend.services import Tracker, create_user


def evaluate(engine):
    corpus = json.loads((ROOT / "examples/semantic_evaluation.json").read_text(encoding="utf-8"))
    user = create_user(engine, dict(name="Evaluation", email="evaluation@example.org", password="local-fixture-only"))
    tracker = Tracker(engine, user.id)
    start = perf_counter()
    with tracker.atomic() as scoped:
        for application in corpus["applications"]:
            fields = dict(application)
            expected = fields.pop("id")
            assert scoped.create_application(fields).id == expected
    service = SemanticSearch(tracker)
    stats = service.stats()
    if stats["pending_snapshot"] or stats["indexed_applications"] != len(corpus["applications"]):
        service.sync()
        stats = service.stats()
        assert stats["indexed_applications"] == len(corpus["applications"])
    index_seconds = perf_counter()-start
    k = service.settings.semantic_top_k
    observations = []
    for item in corpus["queries"]:
        start = perf_counter()
        hits = service.search(item["query"])
        elapsed = (perf_counter()-start)*1000
        relevant = set(item["relevant"])
        ranked = [h["application_id"] for h in hits]
        correct = len(relevant.intersection(ranked))
        rank = next((n for n, ident in enumerate(ranked,1) if ident in relevant), None)
        observations.append(dict(**item, returned=ranked, scores=[round(h["score"],6) for h in hits],
            top_evidence=hits[0] if hits else None, ms=round(elapsed,3),
            precision=correct/k, recall=correct/len(relevant) if relevant else None, rr=1/rank if rank else 0))
    positive = [o for o in observations if o["relevant"]]
    negatives = [o for o in observations if not o["relevant"]]
    a,b = embeddings.embed_documents(["Python backend engineer", "FastAPI server development"])
    store = FaissStore(len(a))
    store.add_vectors([1], [a])
    measured = store.search_vectors(b,1)[0][1]
    cosine = embeddings.cosine_similarity(a,b)
    assert abs(cosine-measured) < 1e-5
    return dict(packages={name:version(name) for name in ("sentence-transformers","faiss-cpu","numpy","torch","transformers")},
        model_dimension=len(a), dtype=str(a.dtype), max_model_tokens=embeddings.load_model().max_seq_length,
        cosine=cosine, faiss_inner_product=measured, stats=stats, index_seconds=round(index_seconds,3),
        queries=len(observations), positive_queries=len(positive), negative_queries=len(negatives), k=k,
        min_score=service.settings.semantic_min_score, precision_at_k=mean(o["precision"] for o in positive),
        recall_at_k=mean(o["recall"] for o in positive), hit_rate_at_k=mean(bool(o["rr"]) for o in positive),
        mrr_at_k=mean(o["rr"] for o in positive), no_match_accuracy=mean(not o["returned"] for o in negatives),
        latency_ms=mean(o["ms"] for o in observations), p95_ms=float(np.percentile([o["ms"] for o in observations],95)),
        observations=observations)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--save-report", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="applymind-semantic-") as tmp:
        os.environ["DATABASE_URL"] = str(URL.create("sqlite", database=str(Path(tmp)/"evaluation.db")))
        command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
        engine = build_engine()
        try:
            result = evaluate(engine)
        finally:
            engine.dispose()
    if args.save_report:
        (ROOT/"examples/phase9_retrieval_results.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "observations"}, indent=2))


if __name__ == "__main__":
    main()
