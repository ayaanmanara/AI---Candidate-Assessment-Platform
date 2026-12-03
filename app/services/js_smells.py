from pathlib import Path

from .js_analyzer import _get_language

FUNCTION_COMPLEXITY_LIMIT = 10
FUNCTION_LENGTH_LIMIT = 50
PARAMETER_LIMIT = 5
NESTING_DEPTH_LIMIT = 3

FUNCTION_NODES = {
    "function_declaration",
    "function_expression",
    "arrow_function",
    "method_definition",
    "generator_function",
    "generator_function_declaration",
}
LOOP_NODES = {
    "for_statement",
    "for_in_statement",
    "for_of_statement",
    "while_statement",
    "do_statement",
}
NESTING_NODES = LOOP_NODES | {
    "if_statement",
    "switch_statement",
    "try_statement",
    "catch_clause",
}


def _function_name(node, source: bytes) -> str:
    """Return a useful name for declarations, methods and assigned callbacks."""
    name_types = {
        "identifier",
        "property_identifier",
        "private_property_identifier",
    }
    for child in node.children:
        if child.type in name_types:
            return source[child.start_byte:child.end_byte].decode(
                "utf-8", errors="replace"
            )

    # Arrow/function expressions inherit a useful label from their assignment.
    parent = node.parent
    if parent is not None and parent.type in {
        "variable_declarator",
        "public_field_definition",
        "pair",
    }:
        for child in parent.children:
            if child.type in name_types:
                return source[child.start_byte:child.end_byte].decode(
                    "utf-8", errors="replace"
                )
    return "anonymous function"


def _parameter_count(node) -> int:
    """Count direct named parameters, including TS optional/rest params."""
    parameter_containers = {
        "formal_parameters",
        "parameters",
        "required_parameters",
        "optional_parameters",
    }
    for child in node.children:
        if child.type in parameter_containers:
            return len(child.named_children)
    # Arrow functions may use a single identifier instead of parentheses.
    if node.type == "arrow_function":
        for child in node.children:
            if child.type == "identifier":
                return 1
    return 0


def _function_metrics(function_node):
    """Measure one function, excluding nested function bodies."""
    complexity = 1
    max_nesting = 0

    def visit(node, nesting_depth=0, is_root=False):
        nonlocal complexity, max_nesting

        if not is_root and node.type in FUNCTION_NODES:
            return

        if node.type in {
            "if_statement",
            *LOOP_NODES,
            "ternary_expression",
            "catch_clause",
            "switch_case",
        } or node.type == "binary_expression" and any(
            child.type in {"&&", "||", "??"} for child in node.children
        ):
            complexity += 1
        next_depth = nesting_depth
        if node.type in NESTING_NODES:
            next_depth += 1
            max_nesting = max(max_nesting, next_depth)

        for child in node.children:
            visit(child, next_depth)

    visit(function_node, is_root=True)
    return complexity, max_nesting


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


def detect_javascript_code_smells(file_path: Path) -> list:
    """
    Detect maintainability smells in JavaScript, JSX, TypeScript and TSX.

    Complexity and nesting are calculated per function. Nested functions are
    analyzed independently and excluded from their parent's metrics.
    """
    findings = []
    language = _get_language(file_path)

    if language is None:
        return [{
            "file": str(file_path),
            "rule_id": "JS000",
            "type": "unsupported_file",
            "message": "Unsupported JavaScript/TypeScript file.",
            "severity": "low",
        }]

    try:
        source = file_path.read_bytes()
        from tree_sitter import Parser

        parser = Parser()
        parser.language = language
        tree = parser.parse(source)
        root = tree.root_node
    except (OSError, UnicodeDecodeError) as error:
        return [{
            "file": str(file_path),
            "rule_id": "JS000",
            "type": "parse_error",
            "message": str(error),
            "severity": "high",
        }]

    total_lines = len(source.decode("utf-8", errors="ignore").splitlines())
    if total_lines > 300:
        findings.append(_finding(
            file_path, "JS001", "large_file",
            f"File contains {total_lines} lines.", "medium", 1, total_lines,
        ))

    # Keep the existing file-level complexity signal for compatibility.
    file_complexity = 1

    for node in _walk_nodes(root):
        if (
            node.type == "if_statement"
            or node.type in LOOP_NODES
            or node.type in {"ternary_expression", "catch_clause", "switch_case"}
            or (
                node.type == "binary_expression"
                and any(
                    child.type in {"&&", "||", "??"}
                    for child in node.children
                )
            )
        ):
            file_complexity += 1

    if file_complexity > FUNCTION_COMPLEXITY_LIMIT:
        findings.append(_finding(
            file_path, "JS002", "high_complexity",
            f"File cyclomatic complexity is {file_complexity}.",
            "high", 1, total_lines,
        ))

    for node in _walk_nodes(root):
        if node.type not in FUNCTION_NODES:
            continue

        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        function_lines = end_line - start_line + 1
        name = _function_name(node, source)

        if function_lines > FUNCTION_LENGTH_LIMIT:
            findings.append(_finding(
                file_path, "JS003", "long_function",
                f"Function '{name}' contains {function_lines} lines "
                f"(limit: {FUNCTION_LENGTH_LIMIT}).",
                "medium", start_line, end_line, name,
            ))

        parameters = _parameter_count(node)
        if parameters > PARAMETER_LIMIT:
            findings.append(_finding(
                file_path, "JS004", "too_many_parameters",
                f"Function '{name}' has {parameters} parameters "
                f"(limit: {PARAMETER_LIMIT}).",
                "medium", start_line, end_line, name,
            ))

        complexity, nesting = _function_metrics(node)
        if complexity > FUNCTION_COMPLEXITY_LIMIT:
            findings.append(_finding(
                file_path, "JS005", "function_high_complexity",
                f"Function '{name}' has cyclomatic complexity {complexity} "
                f"(limit: {FUNCTION_COMPLEXITY_LIMIT}).",
                "high", start_line, end_line, name,
            ))

        if nesting > NESTING_DEPTH_LIMIT:
            findings.append(_finding(
                file_path, "JS006", "deep_nesting",
                f"Function '{name}' reaches nesting depth {nesting} "
                f"(limit: {NESTING_DEPTH_LIMIT}).",
                "medium", start_line, end_line, name,
            ))

    if root.has_error:
        findings.append(_finding(
            file_path, "JS007", "syntax_error",
            "The parser detected syntax errors in this file.",
            "high",
        ))

    return findings


def _walk_nodes(root):
    """Yield all syntax-tree nodes in source order."""
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))
