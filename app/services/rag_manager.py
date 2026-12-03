"""In-memory lifecycle management for repository RAG indexes."""

from __future__ import annotations

from typing import Any

# Indexes remain available after temporary clones are removed. They are scoped
# by assessment task and repository name, and are lost when the API process exits.
_REPOSITORY_INDEXES: dict[str, dict[str, Any]] = {}


def register_repository_index(task_id: str, repository: str, retriever: Any) -> None:
    _REPOSITORY_INDEXES.setdefault(task_id, {})[repository] = retriever


def get_repository_index(task_id: str, repository: str) -> Any | None:
    return _REPOSITORY_INDEXES.get(task_id, {}).get(repository)


def clear_task_indexes(task_id: str) -> None:
    _REPOSITORY_INDEXES.pop(task_id, None)
