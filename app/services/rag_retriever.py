"""Gemini embeddings and FAISS retrieval for repository chunks.

The FAISS index is in-memory and scoped to one assessment. It is not persisted,
so candidate source code is not retained after the assessment process ends.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from app.ai_service import client

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_TOP_K = 5

# Smaller batches and pauses help stay within Gemini free-tier rate limits.
EMBEDDING_BATCH_SIZE = 4
EMBEDDING_BATCH_DELAY_SECONDS = 10
EMBEDDING_MAX_RETRIES = 3


class RepositoryIndexError(RuntimeError):
    """Raised when repository chunks cannot be embedded or indexed."""


def _is_quota_error(error: Exception) -> bool:
    """Identify rate-limit and quota errors returned by the Gemini API."""
    message = str(error).lower()
    status = str(
        getattr(error, "code", "")
        or getattr(error, "status", "")
    ).lower()

    return (
        "429" in message
        or "resource_exhausted" in message
        or "quota" in message
        or "429" in status
        or "resource_exhausted" in status
    )


def _embed_batch(batch: list[str]) -> list[list[float]]:
    """Embed one batch, retrying temporary quota errors."""
    for attempt in range(EMBEDDING_MAX_RETRIES + 1):
        try:
            response = client.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=batch,
            )

            embeddings = getattr(response, "embeddings", None)
            if not embeddings or len(embeddings) != len(batch):
                raise RepositoryIndexError(
                    "Gemini returned an incomplete embedding batch."
                )

            vectors = []
            for embedding in embeddings:
                values = getattr(embedding, "values", None)
                if not values:
                    raise RepositoryIndexError(
                        "Gemini returned an empty embedding."
                    )
                vectors.append(list(values))

            return vectors

        except RepositoryIndexError:
            raise
        except Exception as error:
            if not _is_quota_error(error):
                logger.exception("Gemini embedding request failed")
                raise RepositoryIndexError(
                    "Gemini embedding failed. Check the API configuration."
                ) from error

            if attempt >= EMBEDDING_MAX_RETRIES:
                logger.exception("Gemini embedding quota retries exhausted")
                raise RepositoryIndexError(
                    "Gemini embedding quota exceeded after retries. "
                    "Please wait before trying again."
                ) from error

            delay = 15 * (2**attempt)
            logger.warning(
                "Gemini embedding quota reached. Retrying in %s seconds "
                "(attempt %s/%s).",
                delay,
                attempt + 1,
                EMBEDDING_MAX_RETRIES,
            )
            time.sleep(delay)

    raise RepositoryIndexError("Gemini embedding failed.")


def _embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed texts in small batches with pauses between requests."""
    vectors: list[list[float]] = []

    for offset in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[offset : offset + EMBEDDING_BATCH_SIZE]
        vectors.extend(_embed_batch(batch))

        has_more_batches = offset + EMBEDDING_BATCH_SIZE < len(texts)
        if has_more_batches:
            time.sleep(EMBEDDING_BATCH_DELAY_SECONDS)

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

            if matrix.ndim != 2 or matrix.shape[0] != len(chunks):
                raise RepositoryIndexError(
                    "Gemini returned embeddings with an invalid shape."
                )

            faiss.normalize_L2(matrix)
            self._index = faiss.IndexFlatIP(matrix.shape[1])
            self._index.add(matrix)

        except RepositoryIndexError:
            raise
        except Exception as error:
            logger.exception("Failed to build repository vector index")
            raise RepositoryIndexError(
                "Could not build repository vector index."
            ) from error

    def retrieve(
        self,
        question: str,
        top_k: int = DEFAULT_TOP_K,
    ) -> list[dict[str, Any]]:
        """Return similar chunks with similarity and source metadata."""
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
            raise RepositoryIndexError(
                "Could not retrieve repository context."
            ) from error

        results = []

        for score, index in zip(scores[0], indices[0]):
            if index < 0:
                continue

            result = dict(self._chunks[int(index)])
            result["similarity"] = float(score)
            results.append(result)

        return results
