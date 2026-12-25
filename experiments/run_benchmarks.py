"""内置基准套件消融对比实验脚本：Random vs AST-Guided vs Hybrid (AST+Z3)。

运行所有 4 个内置基准函数 × 3 种模式 × 5 组随机种子（共 60 组独立实验），
记录分支覆盖率收敛曲线、唯一崩溃数、死分支检出数与耗时统计，保存为 JSON 供绘图与论文分析。
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from pyconfuzz.fuzzer import HybridFuzzer
from pyconfuzz.models import FuzzConfig
from pyconfuzz.tracer import render_bug_report_markdown

BENCH_FILE = Path(__file__).resolve().parents[1] / "benchmarks" / "targets.py"
OUT_DIR = Path(__file__).resolve().parents[1] / "experiments" / "results"

TARGETS = [
    "check_triangle_and_ratio",
    "parse_protocol_frame",
    "evaluate_pricing_rule",
    "schedule_window_validator",
]
MODES = ["random", "ast", "hybrid"]
SEEDS = [7, 19, 42, 101, 2026]
ITERATIONS = 400
SAMPLE_INTERVAL = 20


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    reports_dir = OUT_DIR / "benchmark_bug_reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        "iterations": ITERATIONS,
        "seeds": SEEDS,
        "targets": {},
    }

    for func_name in TARGETS:
        summary["targets"][func_name] = {}
        print(f"\n=== Benchmark Target: {func_name} ===")
        for mode in MODES:
            covs: list[float] = []
            crashes_counts: list[int] = []
            times: list[float] = []
            dead_counts: list[int] = []
            z3_counts: list[int] = []
            total_branches = 0
            timelines: list[list[dict[str, Any]]] = []
            sample_crashes: list[dict[str, Any]] = []

            for idx, seed in enumerate(SEEDS):
                cfg = FuzzConfig(
                    mode=mode,
                    iterations=ITERATIONS,
                    random_seed=seed,
                    sample_interval=SAMPLE_INTERVAL,
                    enable_snoop=(mode == "hybrid" and idx == 0),
                    enable_shrink=(idx == 0),
                )
                rep = HybridFuzzer(cfg).fuzz_file_function(BENCH_FILE, func_name)
                total_branches = rep.total_branches
                covs.append(rep.branch_coverage)
                crashes_counts.append(len(rep.crashes))
                times.append(rep.elapsed_seconds)
                dead_counts.append(len(rep.dead_branches))
                z3_counts.append(rep.z3_seeds_generated)
                timelines.append(rep.coverage_timeline)

                if mode == "hybrid" and idx == 0:
                    for c_idx, c in enumerate(rep.crashes, 1):
                        sample_crashes.append(
                            {
                                "signature": c.signature,
                                "exception_type": c.exception_type,
                                "minimized_args": {k: repr(v) for k, v in c.minimized_args.items()},
                                "discovered_at_iter": c.discovered_at_iter,
                                "seed_source": c.seed_source,
                                "has_snoop_trace": bool(c.snoop_trace),
                            }
                        )
                        md = render_bug_report_markdown(c, project_name="benchmarks/targets.py", project_version="0.1.0")
                        (reports_dir / f"{func_name}_crash_{c_idx}_{c.exception_type}.md").write_text(
                            md, encoding="utf-8"
                        )

            # 聚合同迭代步的平均覆盖率曲线
            iter_points = sorted({pt["iter"] for tl in timelines for pt in tl})
            avg_curve = []
            for it in iter_points:
                vals = []
                crash_vals = []
                for tl in timelines:
                    matched = [pt for pt in tl if pt["iter"] == it]
                    if matched:
                        vals.append(matched[0]["coverage_ratio"])
                        crash_vals.append(matched[0]["unique_crashes"])
                if vals:
                    avg_curve.append(
                        {
                            "iter": it,
                            "mean_coverage": round(statistics.mean(vals), 4),
                            "mean_crashes": round(statistics.mean(crash_vals), 3),
                        }
                    )

            row = {
                "total_branches": total_branches,
                "mean_coverage": round(statistics.mean(covs), 4),
                "stdev_coverage": round(statistics.pstdev(covs), 4),
                "mean_crashes": round(statistics.mean(crashes_counts), 3),
                "max_crashes": max(crashes_counts),
                "mean_elapsed_sec": round(statistics.mean(times), 4),
                "dead_branches_detected": max(dead_counts),
                "z3_seeds_generated": max(z3_counts),
                "avg_curve": avg_curve,
                "sample_crashes": sample_crashes,
            }
            summary["targets"][func_name][mode] = row
            print(
                f"  [{mode:6s}] cov={row['mean_coverage']*100:5.1f}% (±{row['stdev_coverage']*100:4.1f}%) | "
                f"crashes={row['mean_crashes']:.2f} (max {row['max_crashes']}) | "
                f"dead={row['dead_branches_detected']} | z3_seeds={row['z3_seeds_generated']} | "
                f"time={row['mean_elapsed_sec']:.3f}s"
            )

    out_path = OUT_DIR / "benchmark_results.json"
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved benchmark results to {out_path}")


if __name__ == "__main__":
    main()
