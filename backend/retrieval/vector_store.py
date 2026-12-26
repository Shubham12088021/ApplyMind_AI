"""Exact cosine search with stable SQL chunk IDs. Persistence accepts binary snapshots."""
from typing import Protocol

import faiss
import numpy as np


class VectorStore(Protocol):
    @property
    def ids(self) -> np.ndarray: ...
    def create_index(self): ...
    def add_vectors(self, ids, vectors): ...
    def search_vectors(self, query, k): ...
    def remove_vectors(self, ids): ...
    def update_vectors(self, ids, vectors): ...
    def save_index(self) -> bytes: ...
    def load_index(self, payload: bytes): ...
    def rebuild_index(self, ids, vectors): ...


class FaissStore:
    def __init__(self, dimension=384):
        faiss.omp_set_num_threads(2)
        self.dimension = dimension
        self.create_index()

    def create_index(self):
        self.index = faiss.IndexIDMap2(faiss.IndexFlatIP(self.dimension))

    def matrix(self, values):
        data = np.ascontiguousarray(values, dtype="float32")
        if data.ndim != 2 or data.shape[1] != self.dimension or not np.allclose(np.linalg.norm(data, axis=1), 1, atol=1e-4):
            raise ValueError("Expected unit vectors with the configured dimension")
        return data

    @property
    def ids(self):
        return faiss.vector_to_array(self.index.id_map)

    def entries(self, ids, vectors):
        keys = np.asarray(ids, dtype=np.int64)
        data = self.matrix(vectors)
        if keys.ndim != 1 or len(keys) != len(data) or len(np.unique(keys)) != len(keys) or (keys < 1).any():
            raise ValueError("Expected a unique positive ID per vector")
        return keys, data

    def add_vectors(self, ids, vectors):
        keys, data = self.entries(ids, vectors)
        if np.intersect1d(self.ids, keys).size:
            raise ValueError("Vector ID already exists")
        self.index.add_with_ids(data, keys)

    def search_vectors(self, query, k):
        if k < 1:
            raise ValueError("K must be positive")
        if not self.index.ntotal:
            return []
        matrix = self.matrix(np.asarray(query).reshape(1, -1))
        scores, ids = self.index.search(matrix, min(k, self.index.ntotal))
        return [(int(key), float(score)) for key, score in zip(ids[0], scores[0])]

    def remove_vectors(self, ids):
        return self.index.remove_ids(np.ascontiguousarray(ids, dtype=np.int64))

    def update_vectors(self, ids, vectors):
        keys, data = self.entries(ids, vectors)
        if not np.isin(keys, self.ids).all():
            raise ValueError("Cannot update an unknown vector")
        self.remove_vectors(keys)
        self.index.add_with_ids(data, keys)

    def save_index(self):
        return faiss.serialize_index(self.index).tobytes()

    def load_index(self, payload):
        index = faiss.deserialize_index(np.frombuffer(payload, dtype=np.uint8))
        if not isinstance(index, faiss.IndexIDMap2) or index.d != self.dimension or index.metric_type != faiss.METRIC_INNER_PRODUCT:
            raise ValueError("Incompatible FAISS snapshot")
        self.index = index

    def rebuild_index(self, ids, vectors):
        keys, data = self.entries(ids, vectors)
        self.create_index()
        self.index.add_with_ids(data, keys)
