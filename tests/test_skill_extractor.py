import os
import unittest
from unittest.mock import patch

os.environ.setdefault("GEMINI_API_KEY", "test-key")

from app.services.skill_extractor import (
    SkillExtractionError,
    _clean_json_response,
    extract_job_skills,
)


class TestSkillExtractorParsing(unittest.TestCase):
    def test_parses_json_response(self):
        payload = _clean_json_response('{"required_skills": [{"name": "Python"}]}')
        self.assertEqual(payload["required_skills"][0]["name"], "Python")

    def test_parses_markdown_fenced_json(self):
        payload = _clean_json_response('```json\n{"required_skills": []}\n```')
        self.assertEqual(payload["required_skills"], [])

    def test_rejects_invalid_json(self):
        with self.assertRaises(SkillExtractionError):
            _clean_json_response("not json")

    def test_rejects_non_object_json(self):
        with self.assertRaises(SkillExtractionError):
            _clean_json_response('["Python"]')


class TestJobSkillExtraction(unittest.TestCase):
    @patch("app.services.skill_extractor.client.models.generate_content")
    def test_extracts_and_deduplicates_skills(self, generate_content):
        generate_content.return_value.text = (
            '{"required_skills": ['
            '{"name": "Python", "category": "programming_language", '
            '"importance": "must_have", "evidence_from_jd": "Python experience"},'
            '{"name": "python", "category": "programming_language", '
            '"importance": "must_have"},'
            '{"name": "Docker", "category": "cloud_devops", '
            '"importance": "nice_to_have", "evidence_from_jd": "Docker is a plus"}'
            ']}'
        )
        result = extract_job_skills("Python experience. Docker is a plus.")
        self.assertEqual(result["total_skills"], 2)
        self.assertEqual(result["must_have_count"], 1)
        self.assertEqual(result["nice_to_have_count"], 1)
        self.assertEqual(
            [skill["name"] for skill in result["required_skills"]],
            ["Python", "Docker"],
        )
        generate_content.assert_called_once()

    def test_rejects_empty_job_description(self):
        with self.assertRaises(ValueError):
            extract_job_skills("   ")

    def test_rejects_oversized_job_description(self):
        with self.assertRaises(ValueError):
            extract_job_skills("x" * 20_001)


if __name__ == "__main__":
    unittest.main()
