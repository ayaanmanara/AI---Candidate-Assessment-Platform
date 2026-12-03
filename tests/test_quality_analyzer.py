import json
import subprocess
from pathlib import Path

from app.services import quality_analyzer


def test_analyze_python_quality_returns_ruff_and_radon_results(
    tmp_path, monkeypatch
):
    source_file = tmp_path / "sample.py"
    source_file.write_text("def add(a, b):\n    return a + b\n")

    def fake_run(command):
        if command[0] == "ruff":
            return subprocess.CompletedProcess(
                command, 1,
                stdout=json.dumps([{
                    "filename": str(source_file),
                    "code": "F401",
                    "message": "Unused import",
                    "location": {"row": 1, "column": 1},
                    "end_location": {"row": 1, "column": 5},
                }]),
                stderr="",
            )
        return subprocess.CompletedProcess(
            command, 0,
            stdout=json.dumps({
                str(source_file): [{
                    "name": "add",
                    "type": "function",
                    "complexity": 1,
                    "rank": "A",
                    "lineno": 1,
                    "endline": 2,
                    "classname": None,
                }]
            }),
            stderr="",
        )

    monkeypatch.setattr(quality_analyzer, "_run_command", fake_run)

    result = quality_analyzer.analyze_python_quality(
        tmp_path, [source_file]
    )

    assert result["ruff"]["available"] is True
    assert result["ruff"]["findings"][0]["rule_id"] == "F401"
    assert result["ruff"]["findings"][0]["file"] == "sample.py"
    assert result["radon"]["available"] is True
    assert result["radon"]["files"]["sample.py"]["blocks"][0]["complexity"] == 1
    assert result["summary"]["ruff_issues"] == 1
    assert result["summary"]["radon_blocks"] == 1


def test_missing_ruff_is_reported_without_raising(tmp_path, monkeypatch):
    source_file = tmp_path / "sample.py"
    source_file.write_text("pass\n")

    def fake_run(command):
        if command[0] == "ruff":
            raise FileNotFoundError
        return subprocess.CompletedProcess(
            command, 0, stdout="{}", stderr=""
        )

    monkeypatch.setattr(quality_analyzer, "_run_command", fake_run)

    result = quality_analyzer.analyze_python_quality(
        tmp_path, [source_file]
    )

    assert result["ruff"]["available"] is False
    assert "not installed" in result["ruff"]["error"]
    assert result["radon"]["available"] is True


def test_tool_timeout_is_reported_without_raising(tmp_path, monkeypatch):
    source_file = tmp_path / "sample.py"
    source_file.write_text("pass\n")

    def fake_run(command):
        raise subprocess.TimeoutExpired(command, 30)

    monkeypatch.setattr(quality_analyzer, "_run_command", fake_run)

    result = quality_analyzer.analyze_python_quality(
        tmp_path, [source_file]
    )

    assert result["ruff"]["available"] is False
    assert result["radon"]["available"] is False
    assert "timed out" in result["ruff"]["error"]


def test_empty_python_file_list_skips_external_tools(tmp_path, monkeypatch):
    def unexpected_run(command):
        raise AssertionError("No tool should run without Python files")

    monkeypatch.setattr(quality_analyzer, "_run_command", unexpected_run)

    result = quality_analyzer.analyze_python_quality(tmp_path, [])

    assert result["ruff"]["available"] is True
    assert result["radon"]["available"] is True
    assert result["summary"]["radon_blocks"] == 0
