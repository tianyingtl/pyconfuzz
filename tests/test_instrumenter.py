"""instrumenter.py 单元测试：验证 LibCST 无损插桩、注释保留与 PySnooper 注入。"""

from pyconfuzz.instrumenter import (
    build_repro_script,
    inject_pysnooper_decorator,
    instrument_source,
    load_instrumented_namespace,
)


def test_libcst_instrumentation_preserves_comments_and_tracks_branches():
    src = '''# 顶部版权注释
def sample(x: int) -> int:
    """保留的函数文档字符串。"""
    # 分支说明注释
    if x > 10:
        return x + 1
    return x - 1
'''
    res = instrument_source(src, target_functions={"sample"}, filename="sample.py")
    assert "# 顶部版权注释" in res.instrumented_source
    assert "# 分支说明注释" in res.instrumented_source
    assert "__pyconfuzz_hit__" in res.diff_text
    assert len(res.branches) >= 3  # entry + if_true + if_false

    hits: set[int] = set()
    ns = load_instrumented_namespace(res, hits)
    assert ns["sample"].__doc__ == "保留的函数文档字符串。"

    assert ns["sample"](20) == 21
    hits_true = set(hits)
    hits.clear()
    assert ns["sample"](3) == 2
    hits_false = set(hits)
    # 两条路径覆盖不同的分支 ID
    assert hits_true != hits_false
    assert len(hits_true | hits_false) == len(res.branches)


def test_inject_pysnooper_decorator_keeps_future_import():
    src = '''from __future__ import annotations

# 保持原注释
def buggy(a: int) -> int:
    return 10 // a
'''
    out = inject_pysnooper_decorator(src, "buggy", depth=2)
    lines = out.splitlines()
    assert lines[0] == "from __future__ import annotations"
    assert "import pysnooper" in out
    assert "@pysnooper.snoop(depth=2, color=False)" in out
    assert "# 保持原注释" in out


def test_build_repro_script_syntax_valid():
    script = build_repro_script("sqlparse", "parse", {"sql": "SELECT 1"}, use_pysnooper=True)
    compile(script, "<repro>", "exec")
    assert "pysnooper.snoop" in script
