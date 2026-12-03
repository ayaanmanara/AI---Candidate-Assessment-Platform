import unittest

from app.services.skill_matcher import match_skills_to_repositories


class SkillMatcherTests(unittest.TestCase):
    def test_matches_skills_and_returns_repository_source_evidence(self):
        skills = [
            {"name": "Python", "importance": "must_have"},
            {"name": "React", "importance": "must_have"},
            {"name": "Docker", "importance": "nice_to_have"},
        ]
        chunks = {
            "api": [{
                "content": "import Python\n# Python service",
                "source": "app/main.py",
                "start_line": 1,
                "end_line": 2,
            }],
            "web": [{
                "content": "import React from 'react';",
                "source": "src/App.jsx",
                "start_line": 1,
                "end_line": 1,
            }],
        }

        result = match_skills_to_repositories(skills, chunks)

        self.assertEqual(result["match_percentage"], 80)
        self.assertEqual(result["matched_skills"], ["Python", "React"])
        self.assertEqual(result["missing_skills"], ["Docker"])
        self.assertEqual(result["required_skills"][0]["evidence"][0]["source"], "app/main.py")
        self.assertEqual(result["required_skills"][1]["matched_repositories"], ["web"])

    def test_does_not_match_skill_as_substring_of_another_identifier(self):
        result = match_skills_to_repositories(
            [{"name": "Go", "importance": "must_have"}],
            {"repo": [{
                "content": "gopher = True\nGoogleCloud = True",
                "source": "main.py",
                "start_line": 1,
                "end_line": 2,
            }]},
        )
        self.assertEqual(result["match_percentage"], 0)
        self.assertEqual(result["missing_skills"], ["Go"])

    def test_empty_skill_list_has_no_percentage(self):
        result = match_skills_to_repositories([], {})
        self.assertIsNone(result["match_percentage"])
        self.assertEqual(result["total_skills"], 0)


if __name__ == "__main__":
    unittest.main()
