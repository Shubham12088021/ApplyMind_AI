"""Terminal diagnostics for the local retrieval engine."""
from backend.retrieval import embeddings
from backend.retrieval.service import SemanticSearch
from backend.retrieval.settings import MODEL
from backend.retrieval.vector_store import FaissStore


def retrieval_command(ui, tracker, verb, argument):
    search = SemanticSearch(tracker)
    if verb in ("/index", "/reindex"):
        count = search.sync(rebuild=verb == "/reindex")
        ui.say(f"Indexed {count} chunks for this profile.")
    elif verb == "/index-stats":
        ui.details("Semantic index", search.stats())
    elif verb == "/embedding":
        text = argument or ui.ask("Text to embed", required=True)
        vector = embeddings.embed_text(text)
        ui.details("Embedding", dict(model=MODEL, device="CPU", dimensions=len(vector), dtype=str(vector.dtype),
            norm=float(vector @ vector)**0.5, first_eight=vector[:8].tolist()))
    else:
        left = argument or ui.ask("First text", required=True)
        right = ui.ask("Second text", required=True)
        a, b = embeddings.embed_documents([left, right])
        store = FaissStore(len(a))
        store.add_vectors([1], [a])
        score = store.search_vectors(b, 1)[0][1]
        ui.say(f"NumPy cosine {embeddings.cosine_similarity(a,b):.7f} · FAISS inner product {score:.7f}")
