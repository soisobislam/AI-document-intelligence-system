"""Text embeddings for semantic search.

`sentence-transformers` (all-MiniLM-L6-v2, 384-d) runs locally and free.
`hash` is a dependency-free fallback (feature hashing of word n-grams) used by
tests and machines without the model; it captures lexical, not semantic, overlap.
"""

import hashlib
import logging
import re
from functools import lru_cache
from typing import Protocol

import numpy as np

from app.config import Settings

log = logging.getLogger(__name__)


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str, dim: int):
        from sentence_transformers import SentenceTransformer  # heavy import, load lazily

        self.model = SentenceTransformer(model_name, device="cpu")
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()


class HashingEmbedder:
    _TOKEN_RE = re.compile(r"[a-z0-9]+")

    def __init__(self, dim: int):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = np.zeros(self.dim, dtype=np.float32)
        tokens = self._TOKEN_RE.findall(text.lower())
        for gram in tokens + [f"{a} {b}" for a, b in zip(tokens, tokens[1:])]:
            digest = hashlib.blake2b(gram.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = np.linalg.norm(vector)
        if norm == 0:
            vector[0] = 1.0  # pgvector cannot compute cosine distance for a zero vector
            return vector.tolist()
        return (vector / norm).tolist()


@lru_cache
def _cached_embedder(provider: str, model_name: str, dim: int) -> Embedder:
    if provider == "sentence-transformers":
        try:
            return SentenceTransformerEmbedder(model_name, dim)
        except Exception as exc:  # missing package or model download failure
            log.warning("Could not load %s (%s); falling back to hashing embedder", model_name, exc)
    return HashingEmbedder(dim)


def get_embedder(settings: Settings) -> Embedder:
    return _cached_embedder(settings.embedding_provider, settings.embedding_model, settings.embedding_dim)


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split on paragraph/line boundaries into chunks of roughly `size` characters."""
    text = text.strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start + size // 2, end), text.rfind(". ", start + size // 2, end))
            if boundary > start:
                end = boundary + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]
