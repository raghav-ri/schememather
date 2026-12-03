"""Multilingual embedding provider interface with sentence-transformers and hashing fallback."""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

TOKEN_PATTERN = re.compile(r"[\w\u0900-\u097F\u0A00-\u0A7F]+", re.UNICODE)


class EmbeddingUnavailableError(RuntimeError):
    """Raised when embedding generation is unavailable (used for fault-injection/degradation)."""


class EmbeddingProvider(ABC):
    """Abstract interface for text embedding models."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Return output vector dimension."""

    @abstractmethod
    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed document/scheme passages."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a search query or entrepreneur profile."""


class HashingMultilingualEmbedder(EmbeddingProvider):
    """Lightweight deterministic multilingual embedder (word + char n-grams) for offline/test fallback."""

    def __init__(self, dim: int = 384) -> None:
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> list[float]:
        vec = np.zeros(self._dim, dtype=np.float32)
        normalized = text.lower().strip()
        if not normalized:
            return vec.tolist()

        tokens = TOKEN_PATTERN.findall(normalized)
        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 2.0))
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    features.append((f"c3:{tok[i : i + 3]}", 1.0))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            raw_int = int.from_bytes(digest, "little")
            idx = raw_int % self._dim
            sign = 1.0 if ((raw_int >> 63) & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = float(np.linalg.norm(vec))
        if norm > 0.0 and not math.isnan(norm):
            vec /= norm
        return vec.tolist()

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)


class SentenceTransformerEmbedder(EmbeddingProvider):
    """Sentence-Transformers multilingual encoder (e.g., multilingual-e5-small)."""

    def __init__(self, model_name: str = "intfloat/multilingual-e5-small", dim: int = 384) -> None:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
        except ImportError as exc:
            raise EmbeddingUnavailableError(
                "sentence-transformers is not installed in this environment"
            ) from exc

        self._model_name = model_name
        self._model = SentenceTransformer(model_name)
        self._dim = dim
        self._is_e5 = "e5" in model_name.lower()

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        prepared = [f"passage: {t}" if self._is_e5 else t for t in texts]
        vectors = self._model.encode(prepared, normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        prepared = f"query: {text}" if self._is_e5 else text
        vector = self._model.encode([prepared], normalize_embeddings=True)[0]
        return vector.tolist()


def build_embedder(
    model_name: str = "intfloat/multilingual-e5-small",
    dim: int = 384,
    *,
    prefer_sentence_transformer: bool = True,
) -> tuple[EmbeddingProvider, bool]:
    """Return (embedder, is_fallback). Falls back gracefully to HashingMultilingualEmbedder."""
    if prefer_sentence_transformer:
        try:
            return SentenceTransformerEmbedder(model_name=model_name, dim=dim), False
        except EmbeddingUnavailableError:
            pass
    return HashingMultilingualEmbedder(dim=dim), True
