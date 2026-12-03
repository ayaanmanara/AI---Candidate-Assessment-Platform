"""Gemini embeddings and FAISS retrieval for repository chunks.

The FAISS index is in-memory and scoped to one assessment. It is not persisted,
so candidate source code is not retained after the assessment process ends.
"""

from __future__ import annotations

import logging
from typing import Any

from app.ai_service import client

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_TOP_K = 5
EMBEDDING_BATCH_SIZE = 32


class RepositoryIndexError(RuntimeError):
    """Raised when repository chunks cannot be embedded or indexed."""


def _embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed text in bounded batches using the configured Gemini client."""
    vectors: list[list[float]] = []

    for offset in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[offset:offset + EMBEDDING_BATCH_SIZE]
        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=batch,
        )
        embeddings = getattr(response, "embeddings", None)
        if not embeddings or len(embeddings) != len(batch):
            raise RepositoryIndexError("Gemini returned an incomplete embedding batch.")

        for embedding in embeddings:
            values = getattr(embedding, "values", None)
            if not values:
                raise RepositoryIndexError("Gemini returned an empty embedding.")
            vectors.append(list(values))

    return vectors


class RepositoryRetriever:
    """Build and query a FAISS index while retaining source metadata."""

    def __init__(self, chunks: list[dict[str, Any]]):
        if not chunks:
            raise ValueError("At least one repository chunk is required.")

        try:
            import faiss
            import numpy as np
        except ImportError as error:
            raise RepositoryIndexError(
                "RAG dependencies are missing. Install requirements-rag.txt."
            ) from error

        self._np = np
        self._faiss = faiss
        self._chunks = chunks

        texts = [
            f"File: {chunk['source']}\n"
            f"Language: {chunk.get('language', 'text')}\n"
            f"Lines: {chunk['start_line']}-{chunk['end_line']}\n"
            f"{chunk['content']}"
            for chunk in chunks
        ]

        try:
            vectors = _embed_texts(texts)
            matrix = np.asarray(vectors, dtype="float32")
            faiss.normalize_L2(matrix)
            self._index = faiss.IndexFlatIP(matrix.shape[1])
            self._index.add(matrix)
        except RepositoryIndexError:
            raise
        except Exception as error:
            logger.exception("Failed to build repository vector index")
            raise RepositoryIndexError("Could not build repository vector index.") from error

    def retrieve(self, question: str, top_k: int = DEFAULT_TOP_K) -> list[dict[str, Any]]:
        """Return the most similar chunks with similarity and source metadata."""
        if not isinstance(question, str) or not question.strip():
            raise ValueError("A non-empty question is required.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        try:
            query_vector = self._np.asarray(
                _embed_texts([question]),
                dtype="float32",
            )
            self._faiss.normalize_L2(query_vector)
            scores, indices = self._index.search(
                query_vector,
                min(top_k, len(self._chunks)),
            )
        except RepositoryIndexError:
            raise
        except Exception as error:
            logger.exception("Repository retrieval failed")
            raise RepositoryIndexError("Could not retrieve repository context.") from error

        results = []
        for score, index in zip(scores[0], indices[0]):
            if index < 0:
                continue
            result = dict(self._chunks[int(index)])
            result["similarity"] = float(score)
            results.append(result)
        return results
