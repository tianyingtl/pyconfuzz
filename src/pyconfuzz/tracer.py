"""模块 5：Delta Debugging 输入最小化与 PySnooper 动态崩溃追踪诊断引擎。

职责：
1. 在保持相同异常签名（异常类型 + 抛出位置）的前提下，对崩溃输入执行自动缩减（Shrinking）；
2. 调用 PySnooper 录制最小复现用例执行过程中的逐行语句与局部变量变化轨迹；
3. 自动导出可直接用于提交至 GitHub Issues 的规范化 Markdown 缺陷诊断报告。
"""

from __future__ import annotations

import platform
import sys
import traceback
from typing import Any, Callable

import pysnooper

from .models import CrashRecord


def compute_crash_signature(exc: BaseException) -> tuple[str, str]:
    """根据异常类型和最内层堆栈位置生成去重签名。"""
    exc_type = type(exc).__name__
    tb_list = traceback.extract_tb(exc.__traceback__)
    if tb_list:
        last = tb_list[-1]
        filename = last.filename.replace("\\", "/").split("/")[-1]
        location = f"{filename}:{last.lineno} in {last.name}"
    else:
        location = "<unknown>"
    return f"{exc_type}@{location}", location


def _matches_signature(
    func: Callable[..., Any],
    args: dict[str, Any],
    target_signature: str,
) -> bool:
    try:
        func(**args)
        return False
    except Exception as exc:
        sig, _ = compute_crash_signature(exc)
        return sig == target_signature


def _shrink_string(
    func: Callable[..., Any],
    base_args: dict[str, Any],
    key: str,
    target_signature: str,
    max_steps: int = 80,
) -> str:
    """结合二分切片与单字符删除（Delta Debugging）缩减触发崩溃的字符串输入。"""
    current = str(base_args[key])
    steps = 0

    # 先尝试空串
    if current and _matches_signature(func, {**base_args, key: ""}, target_signature):
        return ""

    # 阶段 1：按块切分（类似 ddmin 思想）
    granularity = 2
    while len(current) > 1 and steps < max_steps:
        chunk_size = max(1, len(current) // granularity)
        reduced = False
        for start in range(0, len(current), chunk_size):
            steps += 1
            if steps > max_steps:
                break
            candidate = current[:start] + current[start + chunk_size :]
            if candidate != current and _matches_signature(func, {**base_args, key: candidate}, target_signature):
                current = candidate
                granularity = max(2, granularity - 1)
                reduced = True
                break
        if not reduced:
            if granularity >= len(current):
                break
            granularity = min(len(current), granularity * 2)

    return current


def _shrink_int(
    func: Callable[..., Any],
    base_args: dict[str, Any],
    key: str,
    target_signature: str,
) -> int:
    """将整型输入朝 0 方向二分收缩，寻找最小边界反例。"""
    cur = int(base_args[key])
    for quick in (0, 1, -1):
        if abs(quick) < abs(cur) and _matches_signature(func, {**base_args, key: quick}, target_signature):
            return quick

    lo, hi = 0, cur
    for _ in range(20):
        mid = int((lo + hi) / 2)
        if mid == lo or mid == hi:
            break
        if _matches_signature(func, {**base_args, key: mid}, target_signature):
            hi = mid
        else:
            lo = mid
    return hi


def shrink_crash_args(
    func: Callable[..., Any],
    original_args: dict[str, Any],
    target_signature: str,
) -> dict[str, Any]:
    """自动最小化触发崩溃的参数字典。"""
    minimized = dict(original_args)
    for key, val in list(minimized.items()):
        if isinstance(val, str) and len(val) > 1:
            minimized[key] = _shrink_string(func, minimized, key, target_signature)
        elif isinstance(val, bytes) and len(val) > 1:
            s = val.decode("utf-8", errors="ignore")
            if s:
                def _byte_wrapper(**kw: Any) -> Any:
                    kw_b = dict(kw)
                    kw_b[key] = str(kw_b[key]).encode("utf-8")
                    return func(**kw_b)
                shrunk_s = _shrink_string(_byte_wrapper, {**minimized, key: s}, key, target_signature)
                cand_b = shrunk_s.encode("utf-8")
                if _matches_signature(func, {**minimized, key: cand_b}, target_signature):
                    minimized[key] = cand_b
        elif isinstance(val, int) and not isinstance(val, bool) and abs(val) > 1:
            minimized[key] = _shrink_int(func, minimized, key, target_signature)
        elif isinstance(val, list) and len(val) > 1:
            lst = list(val)
            i = 0
            while i < len(lst):
                cand = lst[:i] + lst[i + 1 :]
                if _matches_signature(func, {**minimized, key: cand}, target_signature):
                    lst = cand
                else:
                    i += 1
            minimized[key] = lst
    return minimized


def capture_pysnooper_trace(
    func: Callable[..., Any],
    args: dict[str, Any],
    depth: int = 1,
    max_lines: int = 100,
) -> str:
    """使用 PySnooper 对最小崩溃用例进行动态变量级执行追踪。"""
    captured: list[str] = []

    def _collector(line: str) -> None:
        if len(captured) < max_lines:
            captured.append(line.rstrip("\r\n"))

    # 用 Python 包装函数承载 snoop 装饰器，确保既能追踪纯 Python 函数，也能安全包裹内置/C 扩展包装器
    @pysnooper.snoop(output=_collector, depth=max(1, depth), color=False)
    def _runner(**call_kwargs: Any) -> Any:
        return func(**call_kwargs)

    try:
        _runner(**args)
    except Exception:
        pass

    return "\n".join(captured)


def render_bug_report_markdown(
    crash: CrashRecord,
    project_name: str = "Target Python Project",
    project_version: str = "unknown",
) -> str:
    """将崩溃记录与 PySnooper 变量追踪渲染为标准 GitHub Issue Markdown 文档。"""
    args_preview = ", ".join(f"{k}={v!r}" for k, v in crash.minimized_args.items())
    sections = [
        f"## Bug Report: Unhandled `{crash.exception_type}` in `{crash.function_name}`",
        "",
        "### Summary",
        f"During hybrid fuzzing with **PyConFuzz**, an unhandled `{crash.exception_type}` was triggered in "
        f"`{crash.function_name}` at `{crash.location}`.",
        "",
        "### Environment",
        f"- **Target**: `{project_name}` (`{project_version}`)",
        f"- **Python**: `{sys.version.split()[0]}`",
        f"- **OS**: `{platform.system()} {platform.release()}`",
        f"- **Discovery Mode / Seed Source**: `{crash.seed_source}` (iteration #{crash.discovered_at_iter}, "
        f"{crash.discovered_at_sec:.3f}s)",
        "",
        "### Minimal Reproducer",
        "```python",
        crash.repro_script.strip() or f"{crash.function_name}({args_preview})",
        "```",
        "",
        "### Traceback",
        "```text",
        crash.traceback_text.strip(),
        "```",
    ]
    if crash.snoop_trace:
        sections.extend(
            [
                "",
                "### Dynamic Variable Trace (PySnooper)",
                "```text",
                crash.snoop_trace.strip(),
                "```",
            ]
        )
    return "\n".join(sections) + "\n"
