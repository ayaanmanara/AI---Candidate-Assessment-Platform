"""Deterministic matching of extracted job skills against repository source chunks."""

from __future__ import annotations

import re
from typing import Any


def _skill_pattern(skill_name: str) -> re.Pattern[str]:
    """Match a skill as a token, avoiding accidental substring matches."""
    escaped = re.escape(skill_name.strip())
    return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)


def match_skills_to_repositories(
    extracted_skills: list[dict[str, Any]],
    repository_chunks: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Find explicit skill mentions and retain source-file evidence.

    A skill is considered present only when its name appears in indexed repository
    text. This is a transparent lexical signal, not proof of proficiency.
    """
    evaluated = []
    matched_names = []
    missing_names = []
    weighted_total = 0
    weighted_matched = 0

    for skill in extracted_skills:
        name = skill.get("name", "").strip()
        if not name:
            continue

        importance = skill.get("importance", "must_have")
        weight = 2 if importance == "must_have" else 1
        weighted_total += weight
        pattern = _skill_pattern(name)
        evidence = []

        for repository, chunks in repository_chunks.items():
            for chunk in chunks:
                content = chunk.get("content", "")
                match = pattern.search(content)
                if not match:
                    continue
                evidence.append({
                    "repository": repository,
                    "source": chunk.get("source", ""),
                    "start_line": chunk.get("start_line"),
                    "end_line": chunk.get("end_line"),
                })
                if len(evidence) >= 10:
                    break
            if len(evidence) >= 10:
                break

        is_matched = bool(evidence)
        if is_matched:
            matched_names.append(name)
            weighted_matched += weight
        else:
            missing_names.append(name)

        evaluated.append({
            **skill,
            "matched": is_matched,
            "matched_repositories": list(dict.fromkeys(
                item["repository"] for item in evidence
            )),
            "evidence": evidence,
        })

    percentage = round(weighted_matched / weighted_total * 100) if weighted_total else None
    return {
        "match_percentage": percentage,
        "required_skills": evaluated,
        "matched_skills": matched_names,
        "missing_skills": missing_names,
        "total_skills": len(evaluated),
        "matched_count": len(matched_names),
        "missing_count": len(missing_names),
    }
