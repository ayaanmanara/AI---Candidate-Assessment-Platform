import tempfile
import unittest
from pathlib import Path

from app.services.rag_ingestion import chunk_repository


class TestRepositoryChunking(unittest.TestCase):
    def test_reads_source_and_markdown_with_line_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text(
                "def greet():\n    return 'hello'\n\n"
                "def farewell():\n    return 'bye'\n",
                encoding="utf-8",
            )
            (root / "README.md").write_text(
                "# Project\n\nA sample project.\n",
                encoding="utf-8",
            )

            chunks = chunk_repository(directory)

            self.assertEqual({item["source"] for item in chunks}, {
                "src/app.py", "README.md"
            })
            python_chunk = next(item for item in chunks if item["source"] == "src/app.py")
            self.assertEqual(python_chunk["language"], "py")
            self.assertEqual(python_chunk["start_line"], 1)
            self.assertIn("def greet", python_chunk["content"])

    def test_skips_secrets_and_generated_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "node_modules").mkdir()
            (root / "node_modules" / "vendor.js").write_text("ignored")
            (root / ".env").write_text("API_KEY=do-not-read")
            (root / "main.py").write_text("print('safe')", encoding="utf-8")

            chunks = chunk_repository(directory)

            self.assertEqual(len(chunks), 1)
            self.assertEqual(chunks[0]["source"], "main.py")
            self.assertNotIn("do-not-read", chunks[0]["content"])

    def test_rejects_non_directory_path(self):
        with self.assertRaises(ValueError):
            chunk_repository("/path/that/does/not/exist")


if __name__ == "__main__":
    unittest.main()
