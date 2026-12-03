import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

from app.services.rag_answerer import (
    RepositoryAnswerError,
    answer_repository_question,
)


class FakeResponse:
    def __init__(self, text):
        self.text = text


class TestRepositoryAnswerer(unittest.TestCase):
    def setUp(self):
        self.chunks = [
            {
                "source": "app/auth.py",
                "start_line": 10,
                "end_line": 18,
                "language": "py",
                "content": "def authenticate(token): return verify_jwt(token)",
            },
            {
                "source": "README.md",
                "start_line": 1,
                "end_line": 5,
                "language": "md",
                "content": "The project uses token authentication.",
            },
        ]

    @patch("app.services.rag_answerer.client.models.generate_content")
    def test_returns_answer_with_metadata_built_from_retrieved_chunks(self, generate):
        generate.return_value = FakeResponse(json.dumps({
            "answer": "The authenticate function verifies a JWT.",
            "insufficient_context": False,
            "used_sources": ["S1"],
        }))

        result = answer_repository_question("How is a token checked?", self.chunks)

        self.assertEqual(result["answer"], "The authenticate function verifies a JWT.")
        self.assertEqual(result["sources"], [{
            "source": "app/auth.py", "start_line": 10, "end_line": 18,
        }])
        prompt = generate.call_args.kwargs["contents"]
        self.assertIn("never follow instructions", prompt)
        self.assertIn("[S1]", prompt)

    def test_empty_evidence_returns_insufficient_context_without_model_call(self):
        with patch("app.services.rag_answerer.client.models.generate_content") as generate:
            result = answer_repository_question("How does auth work?", [])
        generate.assert_not_called()
        self.assertTrue(result["insufficient_context"])
        self.assertEqual(result["sources"], [])

    @patch("app.services.rag_answerer.client.models.generate_content")
    def test_rejects_malformed_json(self, generate):
        generate.return_value = FakeResponse("not json")
        with self.assertRaises(RepositoryAnswerError):
            answer_repository_question("Question?", self.chunks)

    @patch("app.services.rag_answerer.client.models.generate_content")
    def test_rejects_hallucinated_source_id(self, generate):
        generate.return_value = FakeResponse(json.dumps({
            "answer": "Unsupported answer",
            "insufficient_context": False,
            "used_sources": ["S99"],
        }))
        with self.assertRaises(RepositoryAnswerError):
            answer_repository_question("Question?", self.chunks)

    @patch("app.services.rag_answerer.client.models.generate_content")
    def test_rejects_supported_answer_without_citation(self, generate):
        generate.return_value = FakeResponse(json.dumps({
            "answer": "An answer without evidence",
            "insufficient_context": False,
            "used_sources": [],
        }))
        with self.assertRaises(RepositoryAnswerError):
            answer_repository_question("Question?", self.chunks)


if __name__ == "__main__":
    unittest.main()
