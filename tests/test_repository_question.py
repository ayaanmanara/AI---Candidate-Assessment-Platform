import os
import unittest
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

from fastapi import HTTPException

from app.api import routes


class FakeRetriever:
    def retrieve(self, question, top_k):
        return [{
            "source": "src/auth.py",
            "start_line": 4,
            "end_line": 12,
            "language": "py",
            "content": "def authenticate(token): ...",
            "similarity": 0.91,
        }]


class TestRepositoryQuestionEndpoint(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.task_id = "rag-question-test-task"
        routes.JOBS_DB[self.task_id] = {
            "status": "COMPLETED",
            "report": {
                "repositories": [
                    {"name": "candidate-api", "rag_status": "ready"}
                ]
            },
        }

    def tearDown(self):
        routes.JOBS_DB.pop(self.task_id, None)

    async def test_answers_question_with_retrieved_sources(self):
        expected = {
            "answer": "The function authenticates a token.",
            "insufficient_context": False,
            "sources": [{
                "source": "src/auth.py",
                "start_line": 4,
                "end_line": 12,
            }],
        }
        with (
            patch.object(
                routes, "get_repository_index", return_value=FakeRetriever()
            ),
            patch.object(
                routes, "answer_repository_question", return_value=expected
            ),
        ):
            result = await routes.ask_repository_question(
                routes.RepositoryQuestionRequest(
                    task_id=self.task_id,
                    repository="candidate-api",
                    question="How is authentication handled?",
                )
            )

        self.assertEqual(result["answer"], expected["answer"])
        self.assertEqual(result["repository"], "candidate-api")
        self.assertEqual(result["sources"], expected["sources"])

    async def test_rejects_unknown_task(self):
        with self.assertRaises(HTTPException) as raised:
            await routes.ask_repository_question(
                routes.RepositoryQuestionRequest(
                    task_id="missing-task",
                    repository="candidate-api",
                    question="Question?",
                )
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_rejects_repository_not_in_assessment(self):
        with self.assertRaises(HTTPException) as raised:
            await routes.ask_repository_question(
                routes.RepositoryQuestionRequest(
                    task_id=self.task_id,
                    repository="not-selected",
                    question="Question?",
                )
            )
        self.assertEqual(raised.exception.status_code, 404)

    async def test_reports_unavailable_index(self):
        with (
            patch.object(routes, "get_repository_index", return_value=None),
            self.assertRaises(HTTPException) as raised,
        ):
            await routes.ask_repository_question(
                routes.RepositoryQuestionRequest(
                    task_id=self.task_id,
                    repository="candidate-api",
                    question="Question?",
                )
            )
        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
