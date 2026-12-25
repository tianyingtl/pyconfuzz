"""模块 6：混合模糊测试主调度引擎（PyConFuzz Core）。

支持三种模式以完成严格消融对比实验：
- random: 纯随机黑盒模糊测试（基线）
- ast:    AST 静态常量字典引导模糊测试
- hybrid: AST 常量字典 + Z3 符号路径约束求解种子 + 覆盖率反馈语料池调度（完整版）

同时支持两类被测对象：
1. 本地 Python 源码文件（采用 LibCST 无损分支插桩，获得精确的分支覆盖率）；
2. 任意已安装的知名 Python 开源项目可调用对象（采用 sys.settrace 轻量行/分支覆盖反馈与执行超时熔断）。
"""

from __future__ import annotations

import inspect
import random
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from .analyzer import analyze_callable, analyze_file, analyze_source
from .instrumenter import (
    InstrumentationResult,
    build_repro_script,
    instrument_file,
    instrument_source,
    load_instrumented_namespace,
)
from .models import CrashRecord, DeadBranch, FunctionAnalysis, FuzzConfig, FuzzReport, Seed
from .mutator import StructuredMutator
from .solver import Z3ConstraintSolver
from .tracer import capture_pysnooper_trace, compute_crash_signature, shrink_crash_args


class _ExecutionTimeout(TimeoutError):
    """单次模糊测试执行超过设定时间上限时由轻量 trace 熔断器抛出。"""


def _call_with_timeout_and_trace(
    func: Callable[..., Any],
    args: dict[str, Any],
    timeout_sec: float,
    package_prefix: str | None = None,
    collect_lines: bool = False,
    covered_sink: set[tuple[str, int]] | None = None,
) -> Any:
    """在纯 Python 帧层面提供跨平台超时熔断，并通过外部 sink 在异常路径下仍保留覆盖反馈。"""
    covered = covered_sink if covered_sink is not None else set()
    deadline = time.perf_counter() + timeout_sec
    step_counter = 0
    prefix_norm = package_prefix.lower() if package_prefix else None

    def _tracer(frame: Any, event: str, arg: Any) -> Any:
        nonlocal step_counter
        step_counter += 1
        if step_counter & 0xFF == 0 and time.perf_counter() > deadline:
            raise _ExecutionTimeout(f"Exceeded {timeout_sec:.2f}s execution budget")
        if collect_lines and event == "line":
            fname = frame.f_code.co_filename
            if prefix_norm is None or fname.lower().startswith(prefix_norm):
                covered.add((fname, frame.f_lineno))
        return _tracer

    prev_trace = sys.gettrace()
    sys.settrace(_tracer)
    try:
        return func(**args)
    finally:
        sys.settrace(prev_trace)


class HybridFuzzer:
    """面向 Python 函数与开源项目 API 的混合符号引导模糊测试引擎。"""

    def __init__(self, config: FuzzConfig | None = None) -> None:
        self.config = config or FuzzConfig()

    def fuzz_source_function(
        self,
        source: str,
        func_name: str,
        source_label: str = "<memory>",
    ) -> FuzzReport:
        """对源码字符串中的指定函数执行 LibCST 分支插桩并运行模糊测试。"""
        analyses = analyze_source(source, include_private=True)
        if func_name not in analyses:
            raise ValueError(f"Function {func_name!r} not found in source")
        analysis = analyses[func_name]

        inst_res = instrument_source(source, target_functions={func_name}, filename=source_label)
        hit_set: set[int] = set()
        ns = load_instrumented_namespace(inst_res, hit_set)
        target_func = ns[func_name]
        total_branches = len(inst_res.branches_for_function(func_name))

        return self._run_loop(
            target_func=target_func,
            analysis=analysis,
            source_label=source_label,
            inst_hit_set=hit_set,
            total_branches=total_branches,
            package_prefix=None,
            inst_result=inst_res,
        )

    def fuzz_file_function(self, path: str | Path, func_name: str) -> FuzzReport:
        """对本地 Python 文件中的指定函数执行模糊测试。"""
        p = Path(path).resolve()
        return self.fuzz_source_function(
            source=p.read_text(encoding="utf-8"),
            func_name=func_name,
            source_label=str(p),
        )

    def fuzz_callable(
        self,
        func: Callable[..., Any],
        param_overrides: dict[str, str] | None = None,
        extra_str_tokens: list[str] | None = None,
        module_import_path: str | None = None,
        package_prefix: str | None = None,
        initial_seeds: list[dict[str, Any]] | None = None,
    ) -> FuzzReport:
        """对已导入的知名 Python 开源项目可调用对象运行覆盖率引导模糊测试。"""
        analysis = analyze_callable(func)
        if param_overrides:
            for p in analysis.params:
                if p.name in param_overrides:
                    p.type_hint = param_overrides[p.name]
        if extra_str_tokens:
            analysis.str_constants = list(dict.fromkeys([*analysis.str_constants, *extra_str_tokens]))

        # 确定目标开源包源码前缀，以便覆盖率反馈聚焦于被测库本身
        if package_prefix is None:
            try:
                src_file = inspect.getsourcefile(func)
                if src_file:
                    package_prefix = str(Path(src_file).resolve().parent)
            except TypeError:
                pass

        label = module_import_path or getattr(func, "__module__", "<callable>")
        return self._run_loop(
            target_func=func,
            analysis=analysis,
            source_label=label,
            inst_hit_set=None,
            total_branches=0,
            package_prefix=package_prefix,
            inst_result=None,
            initial_seeds=initial_seeds,
        )

    def _run_loop(
        self,
        target_func: Callable[..., Any],
        analysis: FunctionAnalysis,
        source_label: str,
        inst_hit_set: set[int] | None,
        total_branches: int,
        package_prefix: str | None,
        inst_result: InstrumentationResult | None,
        initial_seeds: list[dict[str, Any]] | None = None,
    ) -> FuzzReport:
        cfg = self.config
        rng = random.Random(cfg.random_seed)
        mode = cfg.mode.lower()
        use_ast = mode in {"ast", "hybrid"}
        use_z3 = mode == "hybrid"

        mutator = StructuredMutator(
            analysis=analysis,
            rng=rng,
            use_ast_dict=use_ast,
            max_str_len=cfg.max_str_len,
        )

        # 1. 构建初始种子队列
        seed_queue: list[Seed] = []
        dead_branches: list[DeadBranch] = []
        z3_count = 0

        if initial_seeds and mode != "random":
            for raw in initial_seeds:
                seed_queue.append(Seed(args=dict(raw), source="corpus_init", energy=4))

        if use_z3:
            solver = Z3ConstraintSolver()
            z3_seeds, dead_branches = solver.solve_function(analysis)
            z3_count = len(z3_seeds)
            seed_queue.extend(z3_seeds)

        if use_ast:
            seed_queue.extend(mutator.build_ast_seeds())

        # 语料库与全局覆盖集
        corpus: list[Seed] = []
        global_branches: set[int] = set()
        global_lines: set[tuple[str, int]] = set()
        crashes_by_sig: dict[str, CrashRecord] = {}
        timeline: list[dict[str, Any]] = []

        start_ts = time.perf_counter()
        iterations_run = 0

        for i in range(1, cfg.iterations + 1):
            elapsed = time.perf_counter() - start_ts
            if elapsed >= cfg.max_total_seconds:
                break
            iterations_run = i

            # 2. 选择或变异生成本次输入
            if seed_queue:
                seed = seed_queue.pop(0)
                args = dict(seed.args)
                seed_source = seed.source
            elif corpus and mode != "random" and rng.random() < 0.78:
                # 能量加权选择高覆盖种子进行变异
                weights = [max(1, s.energy) for s in corpus]
                parent = rng.choices(corpus, weights=weights, k=1)[0]
                args = mutator.mutate_args(parent.args)
                seed_source = f"mutated:{parent.source}"
            else:
                args = mutator.generate_random_args()
                seed_source = "random"

            # 3. 执行目标函数并采集覆盖率与异常
            if inst_hit_set is not None:
                inst_hit_set.clear()

            caught_exc: Exception | None = None
            line_cov: set[tuple[str, int]] = set()
            try:
                if inst_hit_set is not None:
                    # 插桩模式直接享受极速分支探针，仅保留超时熔断
                    _call_with_timeout_and_trace(
                        target_func,
                        args,
                        timeout_sec=cfg.timeout_per_exec,
                        collect_lines=False,
                    )
                else:
                    _call_with_timeout_and_trace(
                        target_func,
                        args,
                        timeout_sec=cfg.timeout_per_exec,
                        package_prefix=package_prefix,
                        collect_lines=True,
                        covered_sink=line_cov,
                    )
            except Exception as exc:
                caught_exc = exc

            # 4. 更新覆盖率与语料库
            new_cov = 0
            if inst_hit_set is not None:
                diff = inst_hit_set - global_branches
                if diff:
                    new_cov = len(diff)
                    global_branches.update(diff)
            else:
                diff_lines = line_cov - global_lines
                if diff_lines:
                    new_cov = len(diff_lines)
                    global_lines.update(diff_lines)

            if new_cov > 0 and mode != "random":
                corpus.append(
                    Seed(
                        args=dict(args),
                        source=seed_source,
                        energy=min(10, 1 + new_cov * 2),
                        discovered_branches=new_cov,
                    )
                )
                if len(corpus) > 120:
                    corpus.sort(key=lambda s: s.energy, reverse=True)
                    corpus = corpus[:100]

            # 5. 处理未预期异常：去重、最小化、PySnooper 追踪、生成复现脚本
            if caught_exc is not None:
                exc_name = type(caught_exc).__name__
                if exc_name not in cfg.expected_exceptions:
                    sig, loc = compute_crash_signature(caught_exc)
                    if sig not in crashes_by_sig:
                        tb_text = "".join(
                            traceback.format_exception(
                                type(caught_exc), caught_exc, caught_exc.__traceback__
                            )
                        )
                        min_args = (
                            shrink_crash_args(target_func, args, sig)
                            if (cfg.enable_shrink and not isinstance(caught_exc, _ExecutionTimeout))
                            else dict(args)
                        )
                        snoop_text = ""
                        if cfg.enable_snoop and not isinstance(caught_exc, _ExecutionTimeout):
                            snoop_text = capture_pysnooper_trace(
                                target_func,
                                min_args,
                                depth=cfg.snoop_depth,
                            )
                        repro = build_repro_script(
                            module_import_path=source_label,
                            func_name=analysis.name,
                            args=min_args,
                            use_pysnooper=True,
                        )
                        crashes_by_sig[sig] = CrashRecord(
                            signature=sig,
                            function_name=analysis.name,
                            exception_type=exc_name,
                            exception_message=str(caught_exc)[:240],
                            location=loc,
                            original_args=dict(args),
                            minimized_args=min_args,
                            traceback_text=tb_text,
                            snoop_trace=snoop_text,
                            repro_script=repro,
                            discovered_at_iter=i,
                            discovered_at_sec=time.perf_counter() - start_ts,
                            seed_source=seed_source,
                        )

            # 6. 周期采样覆盖率与崩溃收敛曲线（供论文对比实验绘图）
            if i == 1 or i % cfg.sample_interval == 0 or i == cfg.iterations:
                cov_count = len(global_branches) if inst_hit_set is not None else len(global_lines)
                cov_ratio = (cov_count / total_branches) if total_branches > 0 else float(cov_count)
                timeline.append(
                    {
                        "iter": i,
                        "elapsed_sec": round(time.perf_counter() - start_ts, 4),
                        "covered": cov_count,
                        "coverage_ratio": round(cov_ratio, 4),
                        "unique_crashes": len(crashes_by_sig),
                    }
                )

        final_elapsed = time.perf_counter() - start_ts
        covered_final = len(global_branches) if inst_hit_set is not None else len(global_lines)
        ratio_final = (covered_final / total_branches) if total_branches > 0 else 0.0

        return FuzzReport(
            target_name=f"{source_label}::{analysis.name}",
            mode=mode,
            iterations_run=iterations_run,
            elapsed_seconds=final_elapsed,
            total_branches=total_branches,
            covered_branches=covered_final,
            branch_coverage=ratio_final,
            z3_seeds_generated=z3_count,
            dead_branches=dead_branches,
            crashes=list(crashes_by_sig.values()),
            coverage_timeline=timeline,
            corpus_size=len(corpus),
        )
