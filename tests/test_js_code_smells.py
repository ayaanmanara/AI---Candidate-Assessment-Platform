from app.services.js_smells import detect_javascript_code_smells


def _analyze(tmp_path, source, suffix=".js"):
    file_path = tmp_path / f"sample{suffix}"
    file_path.write_text(source, encoding="utf-8")
    return detect_javascript_code_smells(file_path)


def test_detects_function_level_complexity_for_declaration(tmp_path):
    source = """
function choose(value) {
  if (value === 1) {}
  if (value === 2) {}
  if (value === 3) {}
  if (value === 4) {}
  if (value === 5) {}
  if (value === 6) {}
  if (value === 7) {}
  if (value === 8) {}
  if (value === 9) {}
  if (value === 10) {}
}
"""
    findings = _analyze(tmp_path, source)
    finding = next(
        item for item in findings
        if item["type"] == "function_high_complexity"
    )
    assert finding["rule_id"] == "JS005"
    assert finding["function"] == "choose"
    assert finding["start_line"] is not None
    assert finding["severity"] == "high"


def test_detects_deep_nesting_in_arrow_function(tmp_path):
    source = """
const inspect = (value) => {
  if (value) {
    for (const item of value) {
      while (item) {
        if (item.active) {
          return item;
        }
      }
    }
  }
  return null;
};
"""
    findings = _analyze(tmp_path, source)
    finding = next(
        item for item in findings if item["type"] == "deep_nesting"
    )
    assert finding["rule_id"] == "JS006"
    assert finding["function"] == "inspect"
    assert "nesting depth 4" in finding["message"]


def test_counts_typescript_optional_and_rest_parameters(tmp_path):
    source = """
function configure(a, b, c, d, e, ...options: unknown[]) {
  return options;
}
"""
    findings = _analyze(tmp_path, source, ".ts")
    finding = next(
        item for item in findings if item["type"] == "too_many_parameters"
    )
    assert finding["rule_id"] == "JS004"
    assert "6 parameters" in finding["message"]


def test_nested_function_is_analyzed_separately(tmp_path):
    nested_conditions = "".join(
        f"    if (value === {index}) {{}}\n"
        for index in range(11)
    )
    source = (
        "function outer() {\n"
        "  function inner(value) {\n"
        + nested_conditions
        + "  }\n"
        + "  return true;\n"
        + "}\n"
    )
    findings = _analyze(tmp_path, source)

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


def test_clean_javascript_function_has_no_function_level_smells(tmp_path):
    findings = _analyze(
        tmp_path,
        "function add(left, right) {\n  return left + right;\n}\n",
    )
    assert findings == []
