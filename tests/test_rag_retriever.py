import os
import sys
import types
import unittest
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

from app.services.rag_retriever import RepositoryRetriever


class FakeIndex:
    def __init__(self, dimension):
        self.vectors = None

    def add(self, matrix):
        self.vectors = matrix

    def search(self, query, count):
        import numpy as np
        scores = query @ self.vectors.T
        indices = np.argsort(scores[0])[::-1][:count]
        return scores[:, indices], indices.reshape(1, -1)


class TestRepositoryRetriever(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            {
                "source": "auth.py", "start_line": 1, "end_line": 8,
                "language": "py", "content": "JWT authentication middleware",
            },
            {
                "source": "README.md", "start_line": 1, "end_line": 4,
                "language": "md", "content": "Project setup instructions",
            },
        ]

    def test_retrieves_chunks_with_source_metadata(self):
        import numpy as np
        fake_faiss = types.SimpleNamespace(
            IndexFlatIP=FakeIndex,
            normalize_L2=lambda matrix: matrix.__itruediv__(
                np.linalg.norm(matrix, axis=1, keepdims=True)
            ),
        )
        vectors = [[1.0, 0.0], [0.0, 1.0]]
        with (
            patch.dict(sys.modules, {"faiss": fake_faiss}),
            patch(
                "app.services.rag_retriever._embed_texts",
                side_effect=[vectors, [[1.0, 0.0]]],
            ),
        ):
            retriever = RepositoryRetriever(self.chunks)
            results = retriever.retrieve("How does authentication work?")

        self.assertEqual(results[0]["source"], "auth.py")
        self.assertEqual(results[0]["start_line"], 1)
        self.assertGreater(results[0]["similarity"], 0.9)

    def test_rejects_empty_chunks(self):
        with self.assertRaises(ValueError):
            RepositoryRetriever([])

    def test_rejects_empty_question(self):
        # Construction is not needed to validate the public input contract.
        retriever = object.__new__(RepositoryRetriever)
        with self.assertRaises(ValueError):
            retriever.retrieve("  ")


if __name__ == "__main__":
    unittest.main()
