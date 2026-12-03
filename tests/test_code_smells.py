from app.services.smells import detect_code_smells


def _analyze(tmp_path, source):
    file_path = tmp_path / "sample.py"
    file_path.write_text(source, encoding="utf-8")
    return detect_code_smells(file_path)


def test_detects_function_level_complexity_with_line_evidence(tmp_path):
    findings = _analyze(
        tmp_path,
        """def choose(a, b, c, d):
    if a:
        pass
    if b:
        pass
    if c:
        pass
    if d:
        pass
    if a and b and c:
        pass
    if b or c:
        pass
    if a:
        pass
""",
    )

    finding = next(
        item for item in findings
        if item["type"] == "function_high_complexity"
    )
    assert finding["rule_id"] == "PY005"
    assert finding["function"] == "choose"
    assert finding["start_line"] == 1
    assert finding["severity"] == "high"


def test_counts_keyword_only_and_variadic_parameters(tmp_path):
    findings = _analyze(
        tmp_path,
        """def configure(a, b, c, *, d, e, **options):
    return None
""",
    )

    finding = next(
        item for item in findings
        if item["type"] == "too_many_parameters"
    )
    assert "6 parameters" in finding["message"]
    assert finding["rule_id"] == "PY004"


def test_detects_deeply_nested_control_flow(tmp_path):
    findings = _analyze(
        tmp_path,
        """def nested(value):
    if value:
        for item in value:
            while item:
                if item:
                    return item
    return None
""",
    )

    finding = next(
        item for item in findings
        if item["type"] == "deep_nesting"
    )
    assert finding["rule_id"] == "PY006"
    assert "nesting depth 4" in finding["message"]


def test_nested_function_complexity_is_not_counted_in_parent(tmp_path):
    nested_conditions = "".join(
        f"        if value == {index}:\n            pass\n"
        for index in range(11)
    )
    findings = _analyze(
        tmp_path,
        "def outer():\n"
        "    def inner(value):\n"
        + nested_conditions
        + "    return False\n",
    )

    assert not any(
        item.get("function") == "outer"
        and item["type"] == "function_high_complexity"
        for item in findings
    )
    assert any(
        item.get("function") == "inner"
        and item["type"] == "function_high_complexity"
        for item in findings
    )


def test_clean_function_has_no_function_level_smells(tmp_path):
    findings = _analyze(
        tmp_path,
        """def add(left, right):
    return left + right
""",
    )

    assert findings == []
