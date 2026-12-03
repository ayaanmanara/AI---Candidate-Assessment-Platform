import ast
from pathlib import Path

from .metrics import calculate_complexity


FUNCTION_COMPLEXITY_LIMIT = 10
FUNCTION_LENGTH_LIMIT = 50
PARAMETER_LIMIT = 5
NESTING_DEPTH_LIMIT = 3


class _FunctionMetrics(ast.NodeVisitor):
    """Collect metrics for one function without including nested functions."""

    BRANCH_NODES = (
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.IfExp,
        ast.ExceptHandler,
    )
    NESTING_NODES = (
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.Try,
        ast.With,
        ast.AsyncWith,
    )

    def __init__(self):
        self.complexity = 1
        self.max_nesting_depth = 0
        self._nesting_depth = 0

    def visit_FunctionDef(self, node):
        # A nested function is a separate unit of analysis.
        return

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def generic_visit(self, node):
        if isinstance(node, self.BRANCH_NODES):
            self.complexity += 1
        elif isinstance(node, ast.BoolOp):
            self.complexity += max(0, len(node.values) - 1)

        if isinstance(node, self.NESTING_NODES):
            self._nesting_depth += 1
            self.max_nesting_depth = max(
                self.max_nesting_depth,
                self._nesting_depth,
            )
            super().generic_visit(node)
            self._nesting_depth -= 1
            return

        super().generic_visit(node)


def _parameter_count(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count positional, keyword-only, *args and **kwargs parameters."""
    arguments = node.args
    return (
        len(arguments.posonlyargs)
        + len(arguments.args)
        + len(arguments.kwonlyargs)
        + int(arguments.vararg is not None)
        + int(arguments.kwarg is not None)
    )


def _finding(
    file_path: Path,
    rule_id: str,
    finding_type: str,
    message: str,
    severity: str,
    start_line: int | None = None,
    end_line: int | None = None,
    function: str | None = None,
) -> dict:
    result = {
        "file": str(file_path),
        "rule_id": rule_id,
        "type": finding_type,
        "message": message,
        "severity": severity,
    }
    if start_line is not None:
        result["start_line"] = start_line
    if end_line is not None:
        result["end_line"] = end_line
    if function is not None:
        result["function"] = function
    return result


def detect_code_smells(file_path: Path) -> list:
    """
    Detect maintainability smells in a Python file.

    Findings include stable rule IDs and source line locations. Complexity
    and nesting are measured per function, excluding nested function bodies.
    """
    findings = []

    try:
        source = file_path.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
    except (OSError, SyntaxError, UnicodeDecodeError) as error:
        return [{
            "file": str(file_path),
            "rule_id": "PY000",
            "type": "parse_error",
            "message": str(error),
            "severity": "high",
        }]

    total_lines = len(source.splitlines())
    if total_lines > 300:
        findings.append(_finding(
            file_path, "PY001", "large_file",
            f"File contains {total_lines} lines.", "medium",
            1, total_lines,
        ))

    # Preserve the original file-level complexity rule for compatibility.
    file_complexity = calculate_complexity(tree)
    if file_complexity > FUNCTION_COMPLEXITY_LIMIT:
        findings.append(_finding(
            file_path, "PY002", "high_complexity",
            f"File cyclomatic complexity is {file_complexity}.", "high",
            1, total_lines,
        ))

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        end_line = getattr(node, "end_lineno", node.lineno)
        function_lines = end_line - node.lineno + 1
        name = node.name

        if function_lines > FUNCTION_LENGTH_LIMIT:
            findings.append(_finding(
                file_path, "PY003", "long_function",
                f"Function '{name}' contains {function_lines} lines "
                f"(limit: {FUNCTION_LENGTH_LIMIT}).",
                "medium", node.lineno, end_line, name,
            ))

        parameters = _parameter_count(node)
        if parameters > PARAMETER_LIMIT:
            findings.append(_finding(
                file_path, "PY004", "too_many_parameters",
                f"Function '{name}' has {parameters} parameters "
                f"(limit: {PARAMETER_LIMIT}).",
                "medium", node.lineno, end_line, name,
            ))

        metrics = _FunctionMetrics()
        for statement in node.body:
            metrics.visit(statement)

        if metrics.complexity > FUNCTION_COMPLEXITY_LIMIT:
            findings.append(_finding(
                file_path, "PY005", "function_high_complexity",
                f"Function '{name}' has cyclomatic complexity "
                f"{metrics.complexity} (limit: {FUNCTION_COMPLEXITY_LIMIT}).",
                "high", node.lineno, end_line, name,
            ))

        if metrics.max_nesting_depth > NESTING_DEPTH_LIMIT:
            findings.append(_finding(
                file_path, "PY006", "deep_nesting",
                f"Function '{name}' reaches nesting depth "
                f"{metrics.max_nesting_depth} (limit: {NESTING_DEPTH_LIMIT}).",
                "medium", node.lineno, end_line, name,
            ))

    return findings
