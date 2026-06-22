"""Open-source embeddings via sentence-transformers (BAAI/bge-small-en-v1.5).
bge models expect a short instruction prefix on the QUERY side only; passages are
embedded as-is. The model is loaded lazily and cached for the process lifetime."""
import logging
from functools import lru_cache

from app.config import settings

logger = logging.getLogger(__name__)

_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def _model():
    from sentence_transformers import SentenceTransformer  # heavy import, lazy

    logger.info("Loading embedding model %s ...", settings.embedding_model)
    return SentenceTransformer(settings.embedding_model)


def embed_passages(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    vecs = _model().encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [v.tolist() for v in vecs]


def embed_query(text: str) -> list[float]:
    vec = _model().encode(_QUERY_PREFIX + text, normalize_embeddings=True, show_progress_bar=False)
    return vec.tolist()
