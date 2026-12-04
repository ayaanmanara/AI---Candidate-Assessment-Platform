import asyncio
import logging
from typing import Any

from app.services.analyzer import analyze_repository
from app.services.github_service import fetch_github_data
from app.services.rag_ingestion import chunk_repository
from app.services.rag_manager import clear_task_indexes, register_repository_index
from app.services.rag_retriever import RepositoryRetriever
from app.services.repo_cloner import cleanup_cloned_repos, clone_repositories
from app.services.skill_extractor import SkillExtractionError, extract_job_skills
from app.services.skill_matcher import match_skills_to_repositories

logger = logging.getLogger(__name__)

MAX_REPOSITORIES = 3

# In-memory store for task states
# In production, replace with Redis or Postgres
JOBS_DB: dict[str, dict[str, Any]] = {}


def _select_repositories(raw_github: dict) -> list[dict]:
    """Select public, non-fork, non-archived repositories owned by the candidate."""

    selected = []

    repositories = raw_github.get("repositories", {}).get("nodes", [])
    candidate_login = raw_github.get("login", "").lower()

    for repository in repositories:
        if not repository:
            continue
        if repository.get("isFork") or repository.get("isArchived"):
            continue

        owner = repository.get("owner") or {}
        owner_login = owner.get("login", "").lower()
        if owner_login != candidate_login:
            logger.warning(
                "Skipping repository %s because owner is %s, expected %s",
                repository.get("name"), owner_login, candidate_login,
            )
            continue
        selected.append(repository)

    return selected


def _calculate_overall_score(repository_results: list[dict]) -> int | None:
    """Weight analyzable repository scores by their Python code-line counts."""
    weighted_score = 0.0
    total_lines = 0
    for result in repository_results:
        analysis = result.get("analysis")
        if result.get("status") != "analyzed" or not analysis:
            continue
        code_lines = analysis.get("total_code_lines", 0)
        score = analysis.get("static_score", {}).get("total_score")
        if score is None:
            continue
        weight = code_lines or 1
        weighted_score += score * weight
        total_lines += weight
    if not total_lines:
        return None
    return round(weighted_score / total_lines)


async def run_assessment_pipeline(
    task_id: str,
    username: str,
    job_description: str | None,
    selected_repository_names: list[str],
):
    cloned_paths = {}
    clear_task_indexes(task_id)

    try:
        logger.info("Starting candidate analysis for %s", username)
        JOBS_DB[task_id]["status"] = "FETCHING_GITHUB_METADATA"
        raw_github = await fetch_github_data(username)
        eligible_repositories = _select_repositories(raw_github)
        selected_names = set(selected_repository_names)
        selected_repositories = [
            repository for repository in eligible_repositories
            if repository.get("name") in selected_names
        ]

        if not selected_repositories:
            raise ValueError("No valid repositories were selected.")
        if len(selected_repositories) > MAX_REPOSITORIES:
            raise ValueError(
                f"You can select a maximum of {MAX_REPOSITORIES} repositories."
            )

        repo_names = [repository["name"] for repository in selected_repositories]
        logger.info("Selected repositories for %s: %s", username, repo_names)

        JOBS_DB[task_id]["status"] = "CLONING_REPOSITORIES"
        cloned_paths = await asyncio.to_thread(
            clone_repositories, selected_repositories, max_repos=MAX_REPOSITORIES,
        )

        JOBS_DB[task_id]["status"] = "RUNNING_STATIC_ANALYSIS"
        repository_results = []
        repository_chunks_by_name = {}
        repository_results_by_name = {}

        # Run static analysis first, without waiting for Gemini embeddings.
        for repository in selected_repositories:
            name = repository["name"]
            repository_result = {
                "name": name,
                "url": repository.get("url") or f"https://github.com/{username}/{name}",
                "rag_status": "unavailable",
            }

            clone_path = cloned_paths.get(name)
            if not clone_path:
                repository_result.update({
                    "status": "clone_failed",
                    "error": "Repository could not be cloned.",
                    "rag_status": "clone_failed",
                })
                repository_results.append(repository_result)
                repository_results_by_name[name] = repository_result
                logger.warning("Skipping %s because cloning failed", name)
                continue

            try:
                logger.info("Starting static analysis for %s at %s", name, clone_path)
                analysis = await asyncio.to_thread(analyze_repository, clone_path)

                if not analysis.get("files_analyzed"):
                    repository_result.update({
                        "status": "unsupported_for_static_analysis",
                        "analysis": analysis,
                        "static_score": None,
                    })
                    logger.info("Repository %s has no supported source files", name)
                else:
                    repository_result.update({
                        "status": "analyzed",
                        "analysis": analysis,
                        "static_score": analysis["static_score"],
                    })
                    logger.info(
                        "Completed static analysis for %s with score %s",
                        name, analysis["static_score"]["total_score"],
                    )

            except Exception as error:
                repository_result.update({
                    "status": "analysis_failed",
                    "error": str(error),
                })
                logger.exception("Static analysis failed for %s", name)

            repository_results.append(repository_result)
            repository_results_by_name[name] = repository_result

        # Static analysis is complete. Build RAG indexes afterward.
        JOBS_DB[task_id]["status"] = "RUNNING_AI_EVALUATION"

        for repository in selected_repositories:
            name = repository["name"]
            clone_path = cloned_paths.get(name)
            repository_result = repository_results_by_name.get(name)

            if not clone_path or repository_result is None:
                continue

            try:
                logger.info("Starting RAG indexing for repository %s", name)

                chunks = await asyncio.to_thread(chunk_repository, clone_path)
                repository_chunks_by_name[name] = chunks

                if not chunks:
                    repository_result["rag_status"] = "no_supported_content"
                    logger.info("No supported RAG content found for %s", name)
                    continue

                retriever = await asyncio.to_thread(RepositoryRetriever, chunks)
                register_repository_index(task_id, name, retriever)

                repository_result["rag_status"] = "ready"
                repository_result["rag_chunks_indexed"] = len(chunks)

                logger.info(
                    "Completed RAG indexing for %s: %s chunks",
                    name, len(chunks),
                )

            except Exception:
                repository_result["rag_status"] = "indexing_failed"
                logger.exception("RAG indexing failed for repository %s", name)

        overall_static_score = _calculate_overall_score(repository_results)
        logger.info("Overall static score for %s: %s", username, overall_static_score)

        JOBS_DB[task_id]["status"] = "RUNNING_AI_EVALUATION"
        job_match = {"status": "not_provided"}

        if isinstance(job_description, str) and job_description.strip():
            try:
                extracted = await asyncio.to_thread(extract_job_skills, job_description)
                job_match = {
                    "status": "completed",
                    **match_skills_to_repositories(
                        extracted["required_skills"],
                        repository_chunks_by_name,
                    ),
                    "must_have_count": extracted["must_have_count"],
                    "nice_to_have_count": extracted["nice_to_have_count"],
                }
            except (SkillExtractionError, ValueError):
                logger.exception("Job description skill extraction failed for task %s", task_id)
                job_match = {
                    "status": "extraction_failed",
                    "message": "Could not extract technical requirements from the job description.",
                }

        JOBS_DB[task_id]["status"] = "COMPLETED"
        JOBS_DB[task_id]["report"] = {
            "candidate": {
                "username": raw_github.get("login"),
                "avatar_url": raw_github.get("avatarUrl"),
                "total_contributions": (
                    raw_github.get("contributionsCollection", {})
                    .get("contributionCalendar", {})
                    .get("totalContributions", 0)
                ),
            },
            "repositories_analyzed": sum(
                result.get("status") == "analyzed" for result in repository_results
            ),
            "repositories": repository_results,
            "overall_static_score": overall_static_score,
            "job_match": job_match,
        }

    except Exception as error:
        clear_task_indexes(task_id)
        JOBS_DB[task_id]["status"] = "FAILED"
        JOBS_DB[task_id]["error"] = str(error)
        logger.exception("Candidate analysis failed for %s", username)

    finally:
        if cloned_paths:
            cleanup_cloned_repos(cloned_paths)
            logger.info("Cleaned up cloned repositories for %s", username)
