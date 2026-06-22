"""Qdrant vector store wrapper. Stores chunk embeddings with rich payload metadata
(company, doc_type, source_url, dates) so retrieval can be metadata-filtered.

Connection is LAZY: constructing this object does not touch the network, so the app
imports cleanly even when Qdrant is not running yet. The collection is created on
first use.
"""
import logging
import uuid

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from app.config import settings

logger = logging.getLogger(__name__)


class VectorStore:
    def __init__(self) -> None:
        # Client construction does not connect; first request does.
        self.client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=30)
        self.collection = settings.qdrant_collection
        self._ready = False

    def _ensure(self) -> None:
        """Create the collection once, on first use (not at import time)."""
        if self._ready:
            return
        existing = {c.name for c in self.client.get_collections().collections}
        if self.collection not in existing:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=qm.VectorParams(size=settings.embedding_dim, distance=qm.Distance.COSINE),
            )
            logger.info("Created Qdrant collection '%s'", self.collection)
        self._ready = True

    def upsert(self, vectors: list[list[float]], texts: list[str], metadatas: list[dict]) -> int:
        self._ensure()
        points = [
            qm.PointStruct(id=str(uuid.uuid4()), vector=vec, payload={**meta, "text": text})
            for vec, text, meta in zip(vectors, texts, metadatas)
        ]
        if points:
            self.client.upsert(collection_name=self.collection, points=points)
        return len(points)

    def search(self, query_vector: list[float], top_k: int = 5, flt: dict | None = None) -> list[dict]:
        self._ensure()
        qfilter = None
        if flt:
            conditions = [qm.FieldCondition(key=k, match=qm.MatchValue(value=v)) for k, v in flt.items()]
            qfilter = qm.Filter(must=conditions)
        hits = self.client.search(
            collection_name=self.collection,
            query_vector=query_vector,
            limit=top_k,
            query_filter=qfilter,
            with_payload=True,
        )
        return [
            {"text": h.payload.get("text", ""), "score": h.score,
             "metadata": {k: v for k, v in h.payload.items() if k != "text"}}
            for h in hits
        ]

    def ping(self) -> None:
        """Raises if Qdrant is unreachable. Used by verify_setup.py."""
        self.client.get_collections()


# Singleton — safe to import even when Qdrant is down (connects lazily).
vector_store = VectorStore()
