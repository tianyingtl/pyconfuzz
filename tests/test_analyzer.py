"""analyzer.py 单元测试。"""

from pathlib import Path

from pyconfuzz.analyzer import analyze_callable, analyze_file, analyze_source


def test_analyze_source_extracts_params_constants_and_constraints():
    src = '''
MAGIC = "PROTO"

def demo(x: int, msg="hi"):
    """docstring should not pollute constants."""
    if x > 42:
        if msg.startswith("OK"):
            return 100 // (x - 50)
    return 0
'''
    res = analyze_source(src)
    assert "demo" in res
    info = res["demo"]
    assert [p.name for p in info.params] == ["x", "msg"]
    assert info.params[0].type_hint == "int"
    assert info.params[1].type_hint == "str"
    assert 42 in info.int_constants
    assert "OK" in info.str_constants
    assert "PROTO" in info.str_constants
    assert "docstring should not pollute constants." not in info.str_constants
    kinds = {bc.kind for bc in info.branch_constraints}
    assert "branch" in kinds
    assert "div_zero" in kinds


def test_infer_types_without_annotations():
    src = """
def untyped(text, count):
    if text.startswith("A") and count > 10:
        return count - 1
    return 0
"""
    info = analyze_source(src)["untyped"]
    type_map = {p.name: p.type_hint for p in info.params}
    assert type_map["text"] == "str"
    assert type_map["count"] == "int"


def test_analyze_benchmarks_file():
    bench_path = Path(__file__).resolve().parents[1] / "benchmarks" / "targets.py"
    analyses = analyze_file(bench_path)
    assert set(analyses.keys()) == {
        "check_triangle_and_ratio",
        "parse_protocol_frame",
        "evaluate_pricing_rule",
        "schedule_window_validator",
    }


def test_analyze_callable_fallback_for_builtin():
    info = analyze_callable(int)
    assert info.name == "int"
