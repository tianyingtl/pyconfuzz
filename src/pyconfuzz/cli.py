"""模块 7：PyConFuzz 命令行交互入口（scan / solve / instrument / fuzz）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .analyzer import analyze_file
from .fuzzer import HybridFuzzer
from .instrumenter import instrument_file
from .models import FuzzConfig
from .solver import Z3ConstraintSolver
from .tracer import render_bug_report_markdown


def _cmd_scan(args: argparse.Namespace) -> int:
    analyses = analyze_file(args.file, include_private=args.all)
    for name, info in analyses.items():
        param_desc = ", ".join(f"{p.name}: {p.type_hint}" for p in info.params)
        print(f"[FUNC] {name}({param_desc})  L{info.lineno}-L{info.end_lineno}")
        print(f"       branches={info.branch_count}, constraints={len(info.branch_constraints)}")
        print(f"       int_consts={info.int_constants[:10]}, str_consts={info.str_constants[:10]}")
    return 0


def _cmd_solve(args: argparse.Namespace) -> int:
    analyses = analyze_file(args.file, include_private=args.all)
    solver = Z3ConstraintSolver(timeout_ms=args.timeout_ms)
    for name, info in analyses.items():
        if args.func and name != args.func:
            continue
        seeds, dead = solver.solve_function(info)
        print(f"[SOLVE] {name}: generated {len(seeds)} Z3 seeds, detected {len(dead)} dead branches")
        for idx, s in enumerate(seeds, 1):
            print(f"  seed #{idx}: {s.args}")
        for d in dead:
            print(f"  [DEAD] {d.branch_id} -> {' and '.join(d.conditions)}")
    return 0


def _cmd_instrument(args: argparse.Namespace) -> int:
    targets = {args.func} if args.func else None
    res = instrument_file(args.file, target_functions=targets)
    print(f"[INSTRUMENT] {args.file}: inserted {len(res.branches)} branch probes")
    if args.diff:
        print(res.diff_text)
    if args.out:
        Path(args.out).write_text(res.instrumented_source, encoding="utf-8")
        print(f"[SAVED] {args.out}")
    return 0


def _cmd_fuzz(args: argparse.Namespace) -> int:
    cfg = FuzzConfig(
        mode=args.mode,
        iterations=args.iterations,
        random_seed=args.seed,
        enable_snoop=not args.no_snoop,
        enable_shrink=not args.no_shrink,
    )
    fuzzer = HybridFuzzer(cfg)
    report = fuzzer.fuzz_file_function(args.file, args.func)

    print(
        f"[FUZZ] target={report.target_name} mode={report.mode} "
        f"iters={report.iterations_run} time={report.elapsed_seconds:.3f}s"
    )
    print(
        f"       branches={report.covered_branches}/{report.total_branches} "
        f"({report.branch_coverage * 100:.1f}%) z3_seeds={report.z3_seeds_generated} "
        f"dead_branches={len(report.dead_branches)} crashes={len(report.crashes)}"
    )
    for idx, c in enumerate(report.crashes, 1):
        print(
            f"  [CRASH #{idx}] {c.signature} | min_args={c.minimized_args} "
            f"| iter={c.discovered_at_iter} ({c.seed_source})"
        )

    if args.report_dir and report.crashes:
        out_dir = Path(args.report_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx, c in enumerate(report.crashes, 1):
            md = render_bug_report_markdown(c, project_name=Path(args.file).name)
            (out_dir / f"bug_{idx}_{c.exception_type}.md").write_text(md, encoding="utf-8")
        (out_dir / "summary.json").write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[REPORTS] written to {out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pyconfuzz", description="PyConFuzz 混合符号引导模糊测试工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="AST 静态分析源码函数签名、常量与路径约束")
    p_scan.add_argument("file", help="Python 源文件路径")
    p_scan.add_argument("--all", action="store_true", help="包含私有函数")
    p_scan.set_defaults(func_cb=_cmd_scan)

    p_solve = sub.add_parser("solve", help="使用 Z3 求解路径种子并检测不可达死分支")
    p_solve.add_argument("file", help="Python 源文件路径")
    p_solve.add_argument("--func", help="仅求解指定函数")
    p_solve.add_argument("--timeout-ms", type=int, default=250, help="单路径 Z3 求解超时（毫秒）")
    p_solve.add_argument("--all", action="store_true", help="包含私有函数")
    p_solve.set_defaults(func_cb=_cmd_solve)

    p_inst = sub.add_parser("instrument", help="使用 LibCST 对源码执行无损分支插桩")
    p_inst.add_argument("file", help="Python 源文件路径")
    p_inst.add_argument("--func", help="仅插桩指定函数")
    p_inst.add_argument("--diff", action="store_true", help="输出 Unified Diff")
    p_inst.add_argument("--out", help="将插桩结果写入指定路径")
    p_inst.set_defaults(func_cb=_cmd_instrument)

    p_fuzz = sub.add_parser("fuzz", help="运行模糊测试并输出崩溃诊断报告")
    p_fuzz.add_argument("file", help="Python 源文件路径")
    p_fuzz.add_argument("--func", required=True, help="目标函数名称")
    p_fuzz.add_argument("--mode", choices=["random", "ast", "hybrid"], default="hybrid")
    p_fuzz.add_argument("--iterations", type=int, default=400)
    p_fuzz.add_argument("--seed", type=int, default=42)
    p_fuzz.add_argument("--no-snoop", action="store_true")
    p_fuzz.add_argument("--no-shrink", action="store_true")
    p_fuzz.add_argument("--report-dir", help="导出 Bug Report Markdown 与汇总 JSON 的目录")
    p_fuzz.set_defaults(func_cb=_cmd_fuzz)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func_cb(args)


if __name__ == "__main__":
    raise SystemExit(main())
