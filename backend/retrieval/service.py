"""One profile's SQL chunks and serialized FAISS index share a transaction."""
from hashlib import sha256
import re

import numpy as np
from sqlalchemy import func, select

from backend.db.models import Application, DocumentChunk, SearchIndex
from backend.errors import InvalidInput
from . import embeddings
from .documents import chunks
from .settings import model_name, embedding_revision, RetrievalSettings
from .vector_store import FaissStore


class SemanticSearch:
    def __init__(self, tracker, *, settings=None, store_factory=FaissStore):
        self.tracker = tracker
        self.owner = tracker.user_id
        self.settings = settings or RetrievalSettings.load()
        self.store_factory = store_factory

    def _chunk_query(self):
        return select(DocumentChunk).where(DocumentChunk.user_id == self.owner, DocumentChunk.content_hash.is_not(None))

    def _index_application(self, db, app):
        old = {row.content_hash: row for row in db.scalars(self._chunk_query().where(DocumentChunk.application_id == app.id))}
        missing = []
        for part in chunks(app, self.settings):
            row = old.pop(part.digest, None)
            if row is None:
                row = DocumentChunk(application_id=app.id, user_id=self.owner, content_hash=part.digest)
                db.add(row)
            row.chunk_text = part.text
            row.source = part.source
            row.chunk_metadata = dict(company_name=app.company_name, job_role=app.job_role,
                original_text=part.original, start=part.start, end=part.end, tokens=part.tokens)
            if (row.embedding_reference != embedding_revision() or not row.embedding or len(row.embedding) != 384*4
                    or not np.isclose(np.linalg.norm(np.frombuffer(row.embedding, dtype="<f4")), 1, atol=1e-4)):
                missing.append(row)
        for row in old.values():
            db.delete(row)
        batch_size = self.settings.embedding_batch_size
        for offset in range(0, len(missing), batch_size):
            batch = missing[offset:offset+batch_size]
            vectors = embeddings.embed_documents([row.chunk_text for row in batch], batch_size)
            for row, vector in zip(batch, vectors, strict=True):
                row.embedding = vector.astype("<f4", copy=False).tobytes()
                row.embedding_reference = embedding_revision()
        app.search_dirty = False

    def _ready(self, db, force=False):
        snapshot = db.get(SearchIndex, self.owner)
        if snapshot is None:
            snapshot = SearchIndex(user_id=self.owner)
            db.add(snapshot)
        full = force or snapshot.signature != self.settings.signature
        apps = select(Application).where(Application.user_id == self.owner)
        if not full:
            apps = apps.where(Application.search_dirty.is_(True))
        changed = False
        for app in db.scalars(apps.order_by(Application.id)):
            self._index_application(db, app)
            changed = True
        db.flush()
        store = self.store_factory()
        if not (changed or full or snapshot.pending) and snapshot.payload:
            if sha256(snapshot.payload).hexdigest() == snapshot.checksum:
                try:
                    store.load_index(snapshot.payload)
                    expected = list(db.scalars(select(DocumentChunk.id).where(
                        DocumentChunk.user_id == self.owner, DocumentChunk.content_hash.is_not(None))
                        .order_by(DocumentChunk.id)))
                    if sorted(store.ids.tolist()) == expected:
                        return store
                except (RuntimeError, ValueError):
                    pass
        # Rebuilding an exact flat index from cached SQL vectors costs no model calls.
        rows = db.execute(select(DocumentChunk.id, DocumentChunk.embedding)
            .where(DocumentChunk.user_id == self.owner, DocumentChunk.content_hash.is_not(None))
            .order_by(DocumentChunk.id)).all()
        if rows:
            store.rebuild_index([r.id for r in rows], np.stack([np.frombuffer(r.embedding, dtype="<f4") for r in rows]))
        else:
            store.create_index()
        snapshot.payload = store.save_index()
        snapshot.checksum = sha256(snapshot.payload).hexdigest()
        snapshot.signature = self.settings.signature
        snapshot.pending = False
        return store

    def sync(self, *, rebuild=False):
        with self.tracker._session(write=True) as db:
            store = self._ready_checked(db, rebuild)
            return int(len(store.ids))

    def _ready_checked(self, db, force=False):
        try:
            return self._ready(db, force)
        except (RuntimeError, ValueError, OSError) as exc:
            raise InvalidInput("Semantic indexing could not finish. Application data is saved; retry with /index or /reindex.") from exc

    def stats(self):
        with self.tracker._session() as db:
            row = db.get(SearchIndex, self.owner)
            query = self._chunk_query().subquery()
            count, apps = db.execute(select(func.count(query.c.id), func.count(func.distinct(query.c.application_id)))).one()
            dirty = db.scalar(select(func.count()).select_from(Application).where(
                Application.user_id == self.owner, Application.search_dirty.is_(True)))
            return dict(user_id=self.owner, model=model_name(), index_type="IndexIDMap2(IndexFlatIP)", dimension=384,
                chunks=count, indexed_applications=apps, pending_applications=dirty,
                pending_snapshot=bool(dirty or (row and row.pending)), snapshot_bytes=len(row.payload or b"") if row else 0)

    def search(self, query, k=None):
        if not isinstance(query, str) or not query.strip():
            raise InvalidInput("Enter a semantic search question.")
        k = self.settings.semantic_top_k if k is None else k
        if not isinstance(k, int) or not 1 <= k <= 100:
            raise InvalidInput("Top K must be between 1 and 100.")
        # Remove common question framing before encoding the subject of the search.
        subject = re.sub(r"^(?:which|what)\s+(?:jobs|roles|applications|companies|positions)\s+"
            r"(?:require|involve|need|use|focus on|work on)\s+", "", query.strip(), flags=re.I).strip(" ?")
        with self.tracker._session(write=True) as db:
            store = self._ready_checked(db)
            if not len(store.ids) or not subject:
                return []
            vector = embeddings.embed_query(subject)
            # Fetch more neighbours only if an application has several high-scoring chunks.
            results, seen = [], set()
            limit = min(len(store.ids), 2*k)
            while True:
                hits = store.search_vectors(vector, limit)
                ids = [ident for ident, score in hits if score >= self.settings.semantic_min_score]
                matches = {row.id:(row, app) for row, app in db.execute(
                    select(DocumentChunk, Application).join(DocumentChunk.application).where(
                        DocumentChunk.user_id == self.owner, Application.user_id == self.owner, DocumentChunk.id.in_(ids)))}
                for ident, score in hits:
                    if ident not in matches:
                        continue
                    row, app = matches[ident]
                    if app.id in seen:
                        continue
                    seen.add(app.id)
                    results.append(dict(company_name=app.company_name, application_id=app.id, job_role=app.job_role,
                        score=score, excerpt=row.chunk_text, source=row.source, chunk_id=ident))
                    if len(results) == k:
                        return results
                if limit >= len(store.ids) or len(ids) < limit:
                    return results
                limit = min(limit*2, len(store.ids))
