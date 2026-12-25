"""真实知名 Python 开源项目实证评估与缺陷挖掘脚本。

对 8 个高知名度纯 Python 开源库的核心解析 API 运行：
1. 自动扫描目标包源码目录，通过 AST 静态抽取该库的词法/语法常量字典；
2. 对每个目标分别执行 random（基线）与 hybrid（AST 字典 + 覆盖率反馈引导）模糊测试对比；
3. 严格过滤目标库官方文档声明的合法解析拒收异常，仅记录真正未处理的内部缺陷（如 IndexError、
   AttributeError、TypeError、ZeroDivisionError、OverflowError、RecursionError、超时等）；
4. 自动执行 Delta Debugging 最小化、PySnooper 追踪，并导出候选 GitHub Bug Report。
"""

from __future__ import annotations

import ast
import importlib.metadata
import inspect
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import croniter
import dateutil.parser
import dateutil.rrule
import icalendar
import jmespath
import markdown_it
import packaging.requirements
import sqlparse
import tomlkit
import yaml

from pyconfuzz.fuzzer import HybridFuzzer
from pyconfuzz.models import FuzzConfig
from pyconfuzz.tracer import render_bug_report_markdown

OUT_DIR = Path(__file__).resolve().parents[1] / "experiments" / "results"


@dataclass
class OSSTarget:
    project: str
    dist_name: str
    api_name: str
    module_import: str
    func: Callable[..., Any]
    param_overrides: dict[str, str]
    expected_exceptions: tuple[str, ...]
    package_obj: Any
    initial_seeds: list[dict[str, Any]]
    iterations: int = 2500
    max_str_len: int = 256


def extract_package_ast_tokens(package_obj: Any, max_files: int = 18, max_tokens: int = 160) -> list[str]:
    """利用 Python AST 自动从目标开源库核心源码文件（按体量优先）提取词法/语法边界字符串常量。"""
    src_file = inspect.getsourcefile(package_obj)
    if not src_file:
        return []
    pkg_dir = Path(src_file).resolve().parent
    all_py = [p for p in pkg_dir.rglob("*.py") if "test" not in p.name.lower()]
    # 按源码文件体量降序优先扫描核心解析器/词法器文件
    py_files = sorted(all_py, key=lambda p: p.stat().st_size, reverse=True)[:max_files]

    tokens: list[str] = []
    seen: set[str] = set()
    for fpath in py_files:
        try:
            tree = ast.parse(fpath.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        # 剔除模块/类/函数 docstring
        doc_ids: set[int] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    n.body
                    and isinstance(n.body[0], ast.Expr)
                    and isinstance(n.body[0].value, ast.Constant)
                    and isinstance(n.body[0].value.value, str)
                ):
                    doc_ids.add(id(n.body[0].value))
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc_ids:
                val = n.value
                if 1 <= len(val) <= 24 and val not in seen:
                    seen.add(val)
                    tokens.append(val)
                    if len(tokens) >= max_tokens:
                        return tokens
    return tokens


# 为外部库构建显式单字符串入口包装，避免无关可选参数类型噪声
def _sqlparse_format(sql: str) -> Any:
    return sqlparse.format(sql, reindent=True, keyword_case="upper", strip_comments=False)


def _tomlkit_parse(text: str) -> Any:
    return tomlkit.parse(text)


def _markdown_render(text: str) -> Any:
    md = markdown_it.MarkdownIt()
    return md.render(text)


def _croniter_parse(expr: str) -> Any:
    c = croniter.croniter(expr)
    return c.get_next()


def _dateutil_parse(timestr: str) -> Any:
    return dateutil.parser.parse(timestr, fuzzy=True)


def _dateutil_rrule(rule_str: str) -> Any:
    r = dateutil.rrule.rrulestr(rule_str)
    # 仅取前 3 个日程，避免合法无穷规则长时间遍历
    it = iter(r)
    return [next(it) for _ in range(3)]


def _jmespath_compile(expr: str) -> Any:
    compiled = jmespath.compile(expr)
    return compiled.search({"a": [1, 2, {"b": "x"}], "k": True})


def _icalendar_parse(ical_text: str) -> Any:
    return icalendar.Calendar.from_ical(ical_text)


def _pyyaml_safe_load(doc: str) -> Any:
    return yaml.safe_load(doc)


def _packaging_req(req_str: str) -> Any:
    return packaging.requirements.Requirement(req_str)


TARGETS: list[OSSTarget] = [
    OSSTarget(
        project="sqlparse",
        dist_name="sqlparse",
        api_name="sqlparse.format",
        module_import="sqlparse",
        func=_sqlparse_format,
        param_overrides={"sql": "str"},
        expected_exceptions=("SQLParseError", "ValueError"),
        package_obj=sqlparse,
        initial_seeds=[
            {"sql": "SELECT a, b FROM t WHERE x = 1;"},
            {"sql": "SELECT CASE WHEN a=1 THEN (SELECT 2) ELSE 3 END /* c */"},
            {"sql": "WITH cte AS (SELECT 1) INSERT INTO t VALUES (1, 'a')"},
        ],
        iterations=1500,
    ),
    OSSTarget(
        project="tomlkit",
        dist_name="tomlkit",
        api_name="tomlkit.parse",
        module_import="tomlkit",
        func=_tomlkit_parse,
        param_overrides={"text": "str"},
        expected_exceptions=(
            "TOMLKitError",
            "ParseError",
            "MixedArrayTypesError",
            "InvalidNumberOrDateError",
            "InvalidNumberError",
            "InvalidDateTimeError",
            "InvalidCharInStringError",
            "UnexpectedCharError",
            "EmptyKeyError",
            "EmptyTableNameError",
            "InvalidControlChar",
            "InvalidUnicodeValueError",
            "KeyAlreadyPresent",
            "UnexpectedEofError",
            "InternalParserError",
            "NonExistentKey",
            "ValueError",
        ),
        package_obj=tomlkit,
        initial_seeds=[
            {"text": '[table]\nk = "v"\na = [1, 2, 3]\n'},
            {"text": '[[arr]]\nd = 2026-01-01T12:00:00Z\ninline = {a = 1, b = """hi"""}\n'},
            {"text": "a.b.c = 0x1a\nf = inf\n"},
        ],
        iterations=2500,
    ),
    OSSTarget(
        project="markdown-it-py",
        dist_name="markdown-it-py",
        api_name="MarkdownIt.render",
        module_import="markdown_it",
        func=_markdown_render,
        param_overrides={"text": "str"},
        expected_exceptions=("ValueError",),
        package_obj=markdown_it,
        initial_seeds=[
            {"text": "# Title\n\n* **bold** [link](https://example.com)\n"},
            {"text": "> quote\n```py\nx = 1\n```\n| a | b |\n| - | - |\n"},
        ],
        iterations=1500,
    ),
    OSSTarget(
        project="croniter",
        dist_name="croniter",
        api_name="croniter.croniter",
        module_import="croniter",
        func=_croniter_parse,
        param_overrides={"expr": "str"},
        expected_exceptions=(
            "CroniterBadCronError",
            "CroniterBadDateError",
            "CroniterNotAlphaError",
            "CroniterBadTypeRangeError",
            "CroniterUnsupportedSyntaxError",
            "CroniterError",
            "ValueError",
        ),
        package_obj=croniter,
        initial_seeds=[
            {"expr": "*/5 1-3 * * MON-FRI"},
            {"expr": "0 0 L * 5#2"},
            {"expr": "@daily"},
            {"expr": "0 0 1 1 * 0"},
        ],
        iterations=2500,
    ),
    OSSTarget(
        project="python-dateutil (parser)",
        dist_name="python-dateutil",
        api_name="dateutil.parser.parse",
        module_import="dateutil.parser",
        func=_dateutil_parse,
        param_overrides={"timestr": "str"},
        expected_exceptions=("ParserError", "ValueError", "OverflowError"),
        package_obj=dateutil.parser,
        initial_seeds=[
            {"timestr": "2026-12-25T14:30:00+08:00"},
            {"timestr": "Fri, 25 Dec 2026 09:15 AM UTC"},
            {"timestr": "12/25/2026 11:59:59.123456"},
        ],
        iterations=2500,
    ),
    OSSTarget(
        project="python-dateutil (rrule)",
        dist_name="python-dateutil",
        api_name="dateutil.rrule.rrulestr",
        module_import="dateutil.rrule",
        func=_dateutil_rrule,
        param_overrides={"rule_str": "str"},
        expected_exceptions=("ValueError", "StopIteration", "ParserError"),
        package_obj=dateutil.rrule,
        initial_seeds=[
            {"rule_str": "DTSTART:20260101T090000Z\nRRULE:FREQ=DAILY;COUNT=5;INTERVAL=2"},
            {"rule_str": "RRULE:FREQ=MONTHLY;BYDAY=MO,FR;BYSETPOS=-1;UNTIL=20270101T000000Z"},
            {"rule_str": "RRULE:FREQ=WEEKLY;WKST=SU;BYHOUR=9;BYMINUTE=30"},
        ],
        iterations=2500,
    ),
    OSSTarget(
        project="jmespath",
        dist_name="jmespath",
        api_name="jmespath.compile",
        module_import="jmespath",
        func=_jmespath_compile,
        param_overrides={"expr": "str"},
        expected_exceptions=(
            "ParseError",
            "LexerError",
            "IncompleteExpressionError",
            "EmptyExpressionError",
            "UnknownFunctionError",
            "ArityError",
            "VariadictArityError",
            "JMESPathTypeError",
            "JMESPathError",
            "ValueError",
        ),
        package_obj=jmespath,
        initial_seeds=[
            {"expr": "a[?b == 'x'] | length(@)"},
            {"expr": "sort_by(a, &b)[0:2].{k: @}"},
            {"expr": "a[0].b || `123`"},
        ],
        iterations=2500,
    ),
    OSSTarget(
        project="icalendar",
        dist_name="icalendar",
        api_name="Calendar.from_ical",
        module_import="icalendar",
        func=_icalendar_parse,
        param_overrides={"ical_text": "str"},
        expected_exceptions=("ValueError",),
        package_obj=icalendar,
        initial_seeds=[
            {
                "ical_text": (
                    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
                    "DTSTART:20260101T100000Z\r\nSUMMARY:Test\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
                )
            },
            {
                "ical_text": (
                    "BEGIN:VCALENDAR\nBEGIN:VTIMEZONE\nTZID:UTC\n"
                    "END:VTIMEZONE\nEND:VCALENDAR\n"
                )
            },
        ],
        iterations=2000,
    ),
    OSSTarget(
        project="PyYAML",
        dist_name="PyYAML",
        api_name="yaml.safe_load",
        module_import="yaml",
        func=_pyyaml_safe_load,
        param_overrides={"doc": "str"},
        expected_exceptions=(
            "YAMLError",
            "ScannerError",
            "ParserError",
            "ConstructorError",
            "ComposerError",
            "ReaderError",
            "ValueError",
        ),
        package_obj=yaml,
        initial_seeds=[
            {"doc": "---\na: [1, 2, {k: v}]\nb: &anc 42\nc: *anc\n"},
            {"doc": "%YAML 1.2\n---\n!!str 123\n"},
        ],
        iterations=2000,
    ),
    OSSTarget(
        project="packaging",
        dist_name="packaging",
        api_name="packaging.requirements.Requirement",
        module_import="packaging.requirements",
        func=_packaging_req,
        param_overrides={"req_str": "str"},
        expected_exceptions=("InvalidRequirement", "InvalidVersion", "InvalidSpecifier", "ValueError"),
        package_obj=packaging,
        initial_seeds=[
            {"req_str": "requests[security,socks]>=2.28,<3.0; python_version >= '3.8'"},
            {"req_str": "demo @ https://example.com/demo-1.0.whl ; os_name == 'posix'"},
        ],
        iterations=2500,
    ),
]


def main() -> None:
    import warnings
    warnings.filterwarnings("ignore")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    oss_reports_dir = OUT_DIR / "oss_bug_reports"
    oss_reports_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []

    for tgt in TARGETS:
        ver = importlib.metadata.version(tgt.dist_name)
        ast_tokens = extract_package_ast_tokens(tgt.package_obj, max_files=18, max_tokens=160)
        pkg_prefix = str(Path(inspect.getsourcefile(tgt.package_obj)).resolve().parent)
        print(f"\n>>> Target: {tgt.project} v{ver} ({tgt.api_name}) | AST tokens={len(ast_tokens)}")

        # 1. Random 基线模式（纯随机，收集覆盖行数用于公平对比，但关闭覆盖率引导与 AST 字典）
        rand_cfg = FuzzConfig(
            mode="random",
            iterations=tgt.iterations,
            max_total_seconds=15.0,
            timeout_per_exec=0.4,
            random_seed=2026,
            max_str_len=tgt.max_str_len,
            expected_exceptions=tgt.expected_exceptions,
            enable_shrink=True,
            enable_snoop=False,
            sample_interval=100,
        )
        rand_rep = HybridFuzzer(rand_cfg).fuzz_callable(
            tgt.func,
            param_overrides=tgt.param_overrides,
            module_import_path=tgt.module_import,
            package_prefix=pkg_prefix,
        )

        # 2. Hybrid 模式（初始语料种子 + 包级 AST 常量字典 + 覆盖率反馈语料池 + 最小化 + PySnooper）
        hyb_cfg = FuzzConfig(
            mode="hybrid",
            iterations=tgt.iterations,
            max_total_seconds=22.0,
            timeout_per_exec=0.4,
            random_seed=2026,
            max_str_len=tgt.max_str_len,
            expected_exceptions=tgt.expected_exceptions,
            enable_shrink=True,
            enable_snoop=True,
            snoop_depth=2,
            sample_interval=100,
        )
        hyb_rep = HybridFuzzer(hyb_cfg).fuzz_callable(
            tgt.func,
            param_overrides=tgt.param_overrides,
            extra_str_tokens=ast_tokens,
            module_import_path=tgt.module_import,
            package_prefix=pkg_prefix,
            initial_seeds=tgt.initial_seeds,
        )

        print(
            f"  [random] iters={rand_rep.iterations_run} lines={rand_rep.covered_branches} "
            f"crashes={len(rand_rep.crashes)} time={rand_rep.elapsed_seconds:.2f}s"
        )
        print(
            f"  [hybrid] iters={hyb_rep.iterations_run} lines={hyb_rep.covered_branches} "
            f"corpus={hyb_rep.corpus_size} crashes={len(hyb_rep.crashes)} time={hyb_rep.elapsed_seconds:.2f}s"
        )

        # 合并记录 random 和 hybrid 发现的所有去重崩溃（标注发现来源）
        all_crashes = list(hyb_rep.crashes)
        seen_sigs = {c.signature for c in all_crashes}
        for rc in rand_rep.crashes:
            if rc.signature not in seen_sigs:
                seen_sigs.add(rc.signature)
                all_crashes.append(rc)

        crash_entries = []
        safe_proj = tgt.project.replace(" ", "_").replace("(", "").replace(")", "")
        for idx, c in enumerate(all_crashes, 1):
            print(
                f"    [!] CRASH #{idx}: {c.signature} | msg={c.exception_message[:100]!r} "
                f"| min_args={c.minimized_args}"
            )
            md = render_bug_report_markdown(c, project_name=tgt.project, project_version=ver)
            report_file = oss_reports_dir / f"{safe_proj}_crash_{idx}_{c.exception_type}.md"
            report_file.write_text(md, encoding="utf-8")
            crash_entries.append(
                {
                    "signature": c.signature,
                    "exception_type": c.exception_type,
                    "exception_message": c.exception_message,
                    "location": c.location,
                    "minimized_args": {k: repr(v) for k, v in c.minimized_args.items()},
                    "discovered_at_iter": c.discovered_at_iter,
                    "seed_source": c.seed_source,
                    "report_file": str(report_file.name),
                }
            )

        results.append(
            {
                "project": tgt.project,
                "dist_name": tgt.dist_name,
                "version": ver,
                "api_name": tgt.api_name,
                "ast_tokens_extracted": len(ast_tokens),
                "random_iterations": rand_rep.iterations_run,
                "random_lines_covered": rand_rep.covered_branches,
                "random_crashes": len(rand_rep.crashes),
                "random_elapsed_sec": round(rand_rep.elapsed_seconds, 3),
                "hybrid_iterations": hyb_rep.iterations_run,
                "hybrid_lines_covered": hyb_rep.covered_branches,
                "hybrid_corpus_size": hyb_rep.corpus_size,
                "hybrid_crashes": len(hyb_rep.crashes),
                "total_unique_crashes": len(all_crashes),
                "hybrid_elapsed_sec": round(hyb_rep.elapsed_seconds, 3),
                "line_gain_pct": round(
                    ((hyb_rep.covered_branches - rand_rep.covered_branches) / max(1, rand_rep.covered_branches)) * 100,
                    2,
                ),
                "crashes": crash_entries,
            }
        )

    out_json = OUT_DIR / "oss_fuzz_results.json"
    out_json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved OSS fuzzing results to {out_json}")


if __name__ == "__main__":
    main()
