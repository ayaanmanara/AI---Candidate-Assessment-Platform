import json
import subprocess
from pathlib import Path


TOOL_TIMEOUT_SECONDS = 30


def _relative_path(path: str, repo: Path) -> str:
    """Return a repository-relative path where possible."""
    candidate = Path(path)
    try:
        return candidate.resolve().relative_to(repo.resolve()).as_posix()
    except (OSError, ValueError):
        return candidate.name


def _run_command(command: list[str]) -> subprocess.CompletedProcess:
    """Run a quality tool without a shell and with a strict timeout."""
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=TOOL_TIMEOUT_SECONDS,
    )


def _unavailable_result(error: str) -> dict:
    return {
        "available": False,
        "findings": [],
        "error": error,
    }


def _run_ruff(repo: Path, python_files: list[Path]) -> dict:
    try:
        completed = _run_command([
            "ruff",
            "check",
            "--output-format=json",
            *[str(path) for path in python_files],
        ])
    except FileNotFoundError:
        return _unavailable_result("Ruff is not installed.")
    except subprocess.TimeoutExpired:
        return _unavailable_result("Ruff analysis timed out.")
    except OSError as error:
        return _unavailable_result(f"Could not run Ruff: {error}")

    if completed.returncode not in (0, 1):
        return _unavailable_result(
            completed.stderr.strip() or "Ruff could not analyze the files."
        )

    try:
        raw_findings = json.loads(completed.stdout or "[]")
    except json.JSONDecodeError:
        return _unavailable_result("Ruff returned invalid JSON.")

    findings = []
    for item in raw_findings:
        location = item.get("location") or {}
        end_location = item.get("end_location") or {}
        findings.append({
            "file": _relative_path(item.get("filename", ""), repo),
            "tool": "ruff",
            "rule_id": item.get("code"),
            "message": item.get("message", ""),
            "severity": "error" if (item.get("code") or "").startswith(
                ("E", "F")
            ) else "warning",
            "start_line": location.get("row"),
            "start_column": location.get("column"),
            "end_line": end_location.get("row"),
            "end_column": end_location.get("column"),
        })

    return {
        "available": True,
        "findings": findings,
        "error": None,
    }


def _run_radon(repo: Path, python_files: list[Path]) -> dict:
    try:
        completed = _run_command([
            "radon",
            "cc",
            "--json",
            "--show-complexity",
            *[str(path) for path in python_files],
        ])
    except FileNotFoundError:
        return _unavailable_result("Radon is not installed.")
    except subprocess.TimeoutExpired:
        return _unavailable_result("Radon analysis timed out.")
    except OSError as error:
        return _unavailable_result(f"Could not run Radon: {error}")

    if completed.returncode != 0:
        return _unavailable_result(
            completed.stderr.strip() or "Radon could not analyze the files."
        )

    try:
        raw_results = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return _unavailable_result("Radon returned invalid JSON.")

    files = {}
    total_complexity = 0
    total_blocks = 0

    for filename, blocks in raw_results.items():
        normalized_blocks = []
        for block in blocks:
            complexity = block.get("complexity", 0)
            total_complexity += complexity
            total_blocks += 1
            normalized_blocks.append({
                "name": block.get("name"),
                "type": block.get("type"),
                "complexity": complexity,
                "rank": block.get("rank"),
                "start_line": block.get("lineno"),
                "end_line": block.get("endline"),
                "class_name": block.get("classname"),
            })

        files[_relative_path(filename, repo)] = {
            "blocks": normalized_blocks,
            "average_complexity": (
                round(
                    sum(item["complexity"] for item in normalized_blocks)
                    / len(normalized_blocks),
                    2,
                )
                if normalized_blocks else 0
            ),
        }

    return {
        "available": True,
        "files": files,
        "summary": {
            "blocks_analyzed": total_blocks,
            "average_complexity": (
                round(total_complexity / total_blocks, 2)
                if total_blocks else 0
            ),
        },
        "error": None,
    }


def analyze_python_quality(
    repo_path: str | Path,
    python_files: list[Path],
) -> dict:
    """
    Run Ruff linting and Radon complexity analysis on selected Python files.

    Tool failures are reported in the result and do not raise into the
    repository assessment pipeline.
    """
    repo = Path(repo_path)
    files = [Path(path) for path in python_files if Path(path).is_file()]

    if not files:
        empty_tool_result = {
            "available": True,
            "findings": [],
            "error": None,
        }
        return {
            "ruff": empty_tool_result,
            "radon": {
                "available": True,
                "files": {},
                "summary": {
                    "blocks_analyzed": 0,
                    "average_complexity": 0,
                },
                "error": None,
            },
            "summary": {
                "ruff_issues": 0,
                "radon_blocks": 0,
                "average_complexity": 0,
            },
        }

    ruff_result = _run_ruff(repo, files)
    radon_result = _run_radon(repo, files)
    radon_summary = radon_result.get("summary", {})

    return {
        "ruff": ruff_result,
        "radon": radon_result,
        "summary": {
            "ruff_issues": len(ruff_result["findings"]),
            "radon_blocks": radon_summary.get("blocks_analyzed", 0),
            "average_complexity": radon_summary.get(
                "average_complexity", 0
            ),
        },
    }
