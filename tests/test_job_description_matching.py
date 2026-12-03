import asyncio

from app.services import job_manager


class FakeRetriever:
    def retrieve(self, question, top_k=5):
        return []


async def _github_data(username):
    return {
        "login": username,
        "avatarUrl": None,
        "contributionsCollection": {
            "contributionCalendar": {"totalContributions": 2}
        },
        "repositories": {
            "nodes": [{
                "name": "sample",
                "url": "https://github.com/candidate/sample",
                "owner": {"login": username},
                "isFork": False,
                "isArchived": False,
            }]
        },
    }


def test_pipeline_includes_job_skill_matches(monkeypatch, tmp_path):
    repo_path = tmp_path / "sample"
    repo_path.mkdir()
    monkeypatch.setattr(job_manager, "fetch_github_data", _github_data)
    monkeypatch.setattr(
        job_manager,
        "clone_repositories",
        lambda repositories, max_repos: {"sample": str(repo_path)},
    )
    monkeypatch.setattr(job_manager, "chunk_repository", lambda path: [{
        "content": "from fastapi import FastAPI\napp = FastAPI()",
        "source": "app/main.py",
        "start_line": 1,
        "end_line": 2,
        "language": "python",
    }])
    monkeypatch.setattr(job_manager, "RepositoryRetriever", lambda chunks: FakeRetriever())
    monkeypatch.setattr(
        job_manager,
        "analyze_repository",
        lambda path: {
            "files_analyzed": 1,
            "total_code_lines": 2,
            "static_score": {"total_score": 75, "breakdown": {}},
        },
    )
    monkeypatch.setattr(
        job_manager,
        "extract_job_skills",
        lambda description: {
            "required_skills": [
                {
                    "name": "FastAPI",
                    "category": "framework",
                    "importance": "must_have",
                    "evidence_from_jd": "Build APIs with FastAPI",
                },
                {
                    "name": "PostgreSQL",
                    "category": "database",
                    "importance": "nice_to_have",
                    "evidence_from_jd": "PostgreSQL experience preferred",
                },
            ],
            "total_skills": 2,
            "must_have_count": 1,
            "nice_to_have_count": 1,
        },
    )
    monkeypatch.setattr(job_manager, "cleanup_cloned_repos", lambda paths: None)

    task_id = "job-match-test"
    job_manager.JOBS_DB[task_id] = {}
    asyncio.run(
        job_manager.run_assessment_pipeline(
            task_id, "candidate", "FastAPI developer role", ["sample"]
        )
    )

    report = job_manager.JOBS_DB[task_id]["report"]
    assert report["job_match"]["status"] == "completed"
    assert report["job_match"]["match_percentage"] == 67
    assert report["job_match"]["matched_skills"] == ["FastAPI"]
    assert report["job_match"]["missing_skills"] == ["PostgreSQL"]
    assert report["job_match"]["required_skills"][0]["evidence"][0]["source"] == "app/main.py"


def test_pipeline_marks_job_match_not_provided_without_description(monkeypatch, tmp_path):
    repo_path = tmp_path / "sample"
    repo_path.mkdir()
    monkeypatch.setattr(job_manager, "fetch_github_data", _github_data)
    monkeypatch.setattr(
        job_manager,
        "clone_repositories",
        lambda repositories, max_repos: {"sample": str(repo_path)},
    )
    monkeypatch.setattr(job_manager, "chunk_repository", lambda path: [])
    monkeypatch.setattr(job_manager, "analyze_repository", lambda path: {
        "files_analyzed": 0,
        "total_code_lines": 0,
        "static_score": {"total_score": 0, "breakdown": {}},
    })
    monkeypatch.setattr(job_manager, "cleanup_cloned_repos", lambda paths: None)

    task_id = "no-job-description-test"
    job_manager.JOBS_DB[task_id] = {}
    asyncio.run(
        job_manager.run_assessment_pipeline(task_id, "candidate", None, ["sample"])
    )

    assert job_manager.JOBS_DB[task_id]["report"]["job_match"] == {
        "status": "not_provided"
    }
