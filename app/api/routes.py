import asyncio
import uuid

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from pydantic import BaseModel, Field

from app.ai_service import test_gemini
from app.question_generator import generate_questions
from app.services.github_service import GitHubAPIError, fetch_github_data
from app.services.job_manager import (
    JOBS_DB,
    MAX_REPOSITORIES,
    _select_repositories,
    run_assessment_pipeline,
)
from app.services.rag_answerer import RepositoryAnswerError, answer_repository_question
from app.services.rag_manager import get_repository_index
from app.services.rag_retriever import RepositoryIndexError

router = APIRouter()


class AnalyzeRequest(BaseModel):
    github_username: str
    selected_repositories: list[str] = Field(min_length=1, max_length=MAX_REPOSITORIES)
    job_description: str | None = Field(default=None, max_length=20000)


class GenerateQuestionsRequest(BaseModel):
    task_id: str
    repository: str
    selected_categories: list[str]
    job_description: str | None = None


class RepositoryQuestionRequest(BaseModel):
    task_id: str
    repository: str
    question: str = Field(min_length=1, max_length=2000)


@router.get("/test-question-generator")
def test_question_generator():
    questions = generate_questions(
        repository_name="mudvault",
        languages=["Python", "JavaScript"],
        analysis={
            "files": 6, "lines": 317, "functions": 12, "complexity": 17,
            "code_smells": 5, "tests": False, "security_issues": 0,
        },
        selected_categories=["Repository-Based", "Code Understanding", "Improvement"],
        job_description=None,
    )
    return {"questions": questions}


@router.get("/test-gemini")
def test_gemini_endpoint():
    return {"message": test_gemini()}


@router.get("/repositories/{username}")
async def get_repositories(username: str):
    try:
        raw_github = await fetch_github_data(username)
        repositories = _select_repositories(raw_github)
        contribution_calendar = (
            raw_github.get("contributionsCollection", {}).get("contributionCalendar", {})
        )
        total_contributions = contribution_calendar.get("totalContributions", 0)
        contribution_days = [
            day
            for week in contribution_calendar.get("weeks", [])
            for day in week.get("contributionDays", [])
        ]
        active_days = sum(1 for day in contribution_days if day.get("contributionCount", 0) > 0)

        formatted_repositories = []
        for repository in repositories:
            formatted_repositories.append({
                "name": repository.get("name"),
                "description": repository.get("description"),
                "url": repository.get("url"),
                "primary_language": (repository.get("primaryLanguage", {}) or {}).get("name"),
                "languages": [
                    edge.get("node", {}).get("name")
                    for edge in (repository.get("languages", {}).get("edges", []) or [])
                    if edge.get("node")
                ],
                "stars": repository.get("stargazerCount", 0),
                "forks": repository.get("forkCount", 0),
            })

        return {
            "candidate": {
                "username": raw_github.get("login"),
                "name": raw_github.get("name"),
                "avatar_url": raw_github.get("avatarUrl"),
                "bio": raw_github.get("bio"),
                "followers": raw_github.get("followers", {}).get("totalCount", 0),
                "total_contributions": total_contributions,
                "active_days": active_days,
            },
            "repositories": formatted_repositories,
        }
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except (GitHubAPIError, httpx.HTTPError) as error:
        raise HTTPException(status_code=500, detail=f"Failed to fetch repositories: {error!s}")


@router.post("/analyze", status_code=status.HTTP_202_ACCEPTED)
async def start_analysis(request: AnalyzeRequest, background_tasks: BackgroundTasks):
    task_id = str(uuid.uuid4())
    if len(set(request.selected_repositories)) != len(request.selected_repositories):
        raise HTTPException(status_code=422, detail="Duplicate repository selections are not allowed.")

    try:
        raw_github = await fetch_github_data(request.github_username)
        eligible_repositories = _select_repositories(raw_github)
        eligible_names = {repository.get("name") for repository in eligible_repositories}
        unknown_names = [
            name for name in request.selected_repositories if name not in eligible_names
        ]
        if unknown_names:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Repositories must belong to the candidate and must not "
                    "be forks or archived: " + ", ".join(unknown_names)
                ),
            )
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except (GitHubAPIError, httpx.HTTPError) as error:
        raise HTTPException(status_code=502, detail=f"Could not validate GitHub repositories: {error!s}")

    JOBS_DB[task_id] = {
        "status": "QUEUED", "username": request.github_username, "report": None, "error": None,
    }
    background_tasks.add_task(
        run_assessment_pipeline, task_id, request.github_username,
        request.job_description, request.selected_repositories,
    )
    return {
        "task_id": task_id,
        "status": "QUEUED",
        "message": "Candidate analysis started in the background.",
    }


@router.get("/status/{task_id}")
async def get_analysis_status(task_id: str):
    job = JOBS_DB.get(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Task ID not found")
    return {"task_id": task_id, "status": job["status"], "error": job.get("error")}


@router.get("/report/{task_id}")
async def get_analysis_report(task_id: str):
    job = JOBS_DB.get(task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Task ID not found")
    if job["status"] != "COMPLETED":
        raise HTTPException(
            status_code=400,
            detail=f"Report is not ready yet. Current status: {job['status']}",
        )
    return job["report"]


@router.post("/generate-questions")
async def generate_interview_questions(request: GenerateQuestionsRequest):
    job = JOBS_DB.get(request.task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Task ID not found")
    if job["status"] != "COMPLETED":
        raise HTTPException(status_code=400, detail="Repository analysis is not completed yet.")
    report = job.get("report")
    if not report:
        raise HTTPException(status_code=400, detail="Assessment report is not available.")

    repository_result = next(
        (repo for repo in report.get("repositories", []) if repo.get("name") == request.repository),
        None,
    )
    if not repository_result:
        raise HTTPException(status_code=404, detail="Repository not found in this assessment.")

    analysis = repository_result.get("analysis")
    if not analysis:
        raise HTTPException(status_code=400, detail="No static analysis available for this repository.")

    languages = repository_result.get("languages", [])
    return generate_questions(
        repository_name=request.repository,
        languages=languages,
        analysis=analysis,
        selected_categories=request.selected_categories,
        job_description=request.job_description,
    )


@router.post("/repository-question")
async def ask_repository_question(request: RepositoryQuestionRequest):
    """Answer a question using only code retrieved from this assessment's repository."""
    job = JOBS_DB.get(request.task_id)
    if not job:
        raise HTTPException(status_code=404, detail="Task ID not found")
    if job.get("status") != "COMPLETED":
        raise HTTPException(status_code=400, detail="Repository analysis is not completed yet.")

    report = job.get("report") or {}
    repository_result = next(
        (repo for repo in report.get("repositories", []) if repo.get("name") == request.repository),
        None,
    )
    if repository_result is None:
        raise HTTPException(status_code=404, detail="Repository not found in this assessment.")

    retriever = get_repository_index(request.task_id, request.repository)
    if retriever is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "A repository knowledge index is not available. "
                f"Index status: {repository_result.get('rag_status', 'unavailable')}."
            ),
        )

    try:
        retrieved_chunks = await asyncio.to_thread(retriever.retrieve, request.question, 5)
        result = await asyncio.to_thread(
            answer_repository_question, request.question, retrieved_chunks,
        )
        return {
            "task_id": request.task_id,
            "repository": request.repository,
            **result,
        }
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except RepositoryIndexError as error:
        raise HTTPException(status_code=503, detail=str(error))
    except RepositoryAnswerError as error:
        raise HTTPException(status_code=502, detail=str(error))
