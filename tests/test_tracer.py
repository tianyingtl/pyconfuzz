"""tracer.py 单元测试：验证 Delta Debugging 输入缩减与 PySnooper 变量追踪。"""

from pyconfuzz.models import CrashRecord
from pyconfuzz.tracer import (
    capture_pysnooper_trace,
    compute_crash_signature,
    render_bug_report_markdown,
    shrink_crash_args,
)


def _crash_on_bang(text: str) -> int:
    if "!" in text:
        raise IndexError("unexpected bang")
    return len(text)


def test_shrink_crash_args_reduces_string_to_minimal_poc():
    original = {"text": "aaaaaabbbbbb!ccccccdddddd"}
    try:
        _crash_on_bang(**original)
    except Exception as exc:
        sig, _ = compute_crash_signature(exc)
    minimized = shrink_crash_args(_crash_on_bang, original, sig)
    assert minimized["text"] == "!"


def test_capture_pysnooper_trace_records_variables_and_exception():
    def divide_bad(x: int) -> int:
        denom = x - 5
        return 100 // denom

    trace = capture_pysnooper_trace(divide_bad, {"x": 5}, depth=2)
    assert "denom" in trace
    assert "ZeroDivisionError" in trace or "100 // denom" in trace


def test_render_bug_report_markdown():
    rec = CrashRecord(
        signature="ZeroDivisionError@demo.py:3 in divide_bad",
        function_name="divide_bad",
        exception_type="ZeroDivisionError",
        exception_message="integer division or modulo by zero",
        location="demo.py:3 in divide_bad",
        original_args={"x": 5},
        minimized_args={"x": 5},
        traceback_text="ZeroDivisionError: integer division or modulo by zero",
        snoop_trace="New var:....... denom = 0",
        repro_script="divide_bad(x=5)",
        discovered_at_iter=1,
        discovered_at_sec=0.012,
        seed_source="z3",
    )
    md = render_bug_report_markdown(rec, project_name="demo", project_version="1.0.0")
    assert "## Bug Report:" in md
    assert "PySnooper" in md
    assert "divide_bad(x=5)" in md
