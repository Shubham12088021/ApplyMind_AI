from functools import lru_cache

from backend.errors import InvalidInput
from .settings import MODEL, REVISION, CLOUD_MODEL, cloud_enabled


@lru_cache(maxsize=1)
def load_model():
    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(min(2, torch.get_num_threads()))
    try:
        model = SentenceTransformer(MODEL, revision=REVISION, device="cpu", local_files_only=True)
    except (OSError, ValueError, RuntimeError) as exc:
        raise InvalidInput("MiniLM is unavailable locally. Run python -m scripts.index_applications --download-model.") from exc
    if model.get_embedding_dimension() != 384:
        raise InvalidInput("Unexpected MiniLM embedding dimension.")
    return model


def get_embedding_dimension():
    if cloud_enabled():
        return 384
    return load_model().get_embedding_dimension()


def embed_documents(texts, batch_size=8):
    import numpy as np
    texts = list(texts)
    if any(not isinstance(t, str) or not t.strip() for t in texts):
        raise InvalidInput("Enter nonempty text to embed.")
    dimension = get_embedding_dimension()
    if not texts:
        return np.empty((0, dimension), dtype=np.float32)
    if cloud_enabled():
        return cloud_embeddings(texts, batch_size)
    try:
        values = np.ascontiguousarray(load_model().encode(texts, batch_size=batch_size, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False), dtype=np.float32)
    except (RuntimeError, ValueError, OSError) as exc:
        raise InvalidInput("MiniLM could not encode the text. Retry when the local model is available.") from exc
    if values.shape != (len(texts), dimension) or not np.allclose(np.linalg.norm(values, axis=1), 1, atol=1e-4):
        raise InvalidInput("Invalid embeddings returned by MiniLM.")
    return values


def cloud_embeddings(texts, batch_size):
    import os
    import httpx
    import numpy as np
    from dotenv import dotenv_values
    from backend.db.connection import ROOT
    env = {**dotenv_values(ROOT / ".env"), **os.environ}
    account, token = env.get("CLOUDFLARE_ACCOUNT_ID"), env.get("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        raise InvalidInput("Configure Cloudflare Workers AI credentials.")
    values = []
    try:
        for start in range(0, len(texts), batch_size):
            response = httpx.post(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{CLOUD_MODEL}",
                headers={"Authorization": "Bearer " + token}, json={"text": texts[start:start+batch_size]}, timeout=45)
            response.raise_for_status()
            values.extend(response.json()["result"]["data"])
        matrix = np.asarray(values, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        if matrix.shape != (len(texts), 384) or not np.isfinite(matrix).all() or (norms == 0).any():
            raise ValueError
        return np.ascontiguousarray(matrix / norms, dtype=np.float32)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise InvalidInput("Cloudflare embeddings unavailable or quota exhausted.") from None


def embed_text(text):
    return embed_documents([text])[0]


def embed_query(query):
    return embed_text(query)


def cosine_similarity(left, right):
    import numpy as np
    a, b = np.asarray(left, dtype=np.float64), np.asarray(right, dtype=np.float64)
    if a.ndim != 1 or b.shape != a.shape:
        raise ValueError("Expected equal-length vectors")
    denominator = np.linalg.norm(a) * np.linalg.norm(b)
    if not np.isfinite(denominator) or denominator == 0:
        raise ValueError("Expected finite, nonzero vectors")
    return float(np.dot(a, b) / denominator)
