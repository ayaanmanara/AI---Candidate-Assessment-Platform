import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def github_user():
    return {
        "login": "torvalds",
        "name": "Linus Torvalds",
        "avatarUrl": "https://example.com/avatar.png",
        "bio": "Linux creator",
        "followers": {"totalCount": 100},
        "contributionsCollection": {
            "contributionCalendar": {
                "totalContributions": 25,
                "weeks": [],
            }
        },
        "repositories": {
            "nodes": [
                {
                    "name": "linux",
                    "description": "Linux kernel",
                    "url": "https://github.com/torvalds/linux",
                    "owner": {"login": "torvalds"},
                    "isFork": False,
                    "isArchived": False,
                    "stargazerCount": 1200,
                    "forkCount": 300,
                    "primaryLanguage": {"name": "C"},
                    "languages": {"edges": []},
                },
                {
                    "name": "project-two",
                    "description": "Another project",
                    "url": "https://github.com/torvalds/project-two",
                    "owner": {"login": "torvalds"},
                    "isFork": False,
                    "isArchived": False,
                    "stargazerCount": 200,
                    "forkCount": 10,
                    "primaryLanguage": {"name": "Python"},
                    "languages": {"edges": []},
                },
                {
                    "name": "forked-project",
                    "description": "Fork",
                    "url": "https://github.com/torvalds/forked-project",
                    "owner": {"login": "torvalds"},
                    "isFork": True,
                    "isArchived": False,
                    "stargazerCount": 5,
                    "forkCount": 1,
                    "primaryLanguage": {"name": "Python"},
                    "languages": {"edges": []},
                },
                {
                    "name": "archived-project",
                    "description": "Archived",
                    "url": "https://github.com/torvalds/archived-project",
                    "owner": {"login": "torvalds"},
                    "isFork": False,
                    "isArchived": True,
                    "stargazerCount": 1,
                    "forkCount": 0,
                    "primaryLanguage": {"name": "Python"},
                    "languages": {"edges": []},
                },
            ]
        },
    }


@pytest.fixture
def mock_github(monkeypatch):
    async def fake_fetch(username):
        assert username == "torvalds"
        return github_user()

    monkeypatch.setattr("app.api.routes.fetch_github_data", fake_fetch)


def test_repository_list_excludes_forks_and_archived_repositories(
    mock_github,
):
    response = client.get("/api/v1/repositories/torvalds")

    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate"]["username"] == "torvalds"
    assert [repo["name"] for repo in payload["repositories"]] == [
        "linux",
        "project-two",
    ]


def test_empty_repository_selection_is_rejected(mock_github):
    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": [],
        },
    )

    assert response.status_code == 422


def test_more_than_max_selected_repositories_is_rejected(mock_github):
    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": [
                "repo-one",
                "repo-two",
                "repo-three",
                "repo-four",
            ],
        },
    )

    assert response.status_code == 422


def test_duplicate_repository_selections_are_rejected(mock_github):
    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": ["linux", "linux"],
        },
    )

    assert response.status_code == 422


def test_repository_not_owned_by_candidate_cannot_be_selected(mock_github):
    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": ["someone-elses-private-project"],
        },
    )

    assert response.status_code == 400


def test_forked_repository_cannot_be_selected(mock_github):
    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": ["forked-project"],
        },
    )

    assert response.status_code == 400


def test_only_selected_repositories_are_passed_to_pipeline(
    monkeypatch,
    mock_github,
):
    calls = []

    async def fake_pipeline(task_id, username, job_description, selected):
        calls.append((username, selected))

    monkeypatch.setattr(
        "app.api.routes.run_assessment_pipeline",
        fake_pipeline,
    )

    response = client.post(
        "/api/v1/analyze",
        json={
            "github_username": "torvalds",
            "job_description": "Python developer",
            "selected_repositories": ["linux"],
        },
    )

    assert response.status_code == 202
    assert response.json()["status"] == "QUEUED"
    assert calls == [("torvalds", ["linux"])]
