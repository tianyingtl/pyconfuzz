"""PyConFuzz 核心数据模型定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ParamSpec:
    """函数参数静态元信息。"""

    name: str
    type_hint: str = "Any"
    has_default: bool = False
    default_value: Any = None
    kind: str = "positional_or_keyword"


@dataclass(slots=True)
class BranchConstraint:
    """从单条控制流路径提取出的符号约束链。"""

    function_name: str
    branch_id: str
    lineno: int
    conditions: list[str]
    condition_asts: list[Any] = field(default_factory=list, repr=False)
    assignments: list[tuple[str, Any]] = field(default_factory=list, repr=False)
    kind: str = "branch"  # "branch" | "div_zero" | "assert_fail"


@dataclass(slots=True)
class DeadBranch:
    """经 Z3 判定为不可满足（UNSAT）的不可达分支记录。"""

    function_name: str
    branch_id: str
    lineno: int
    conditions: list[str]
    reason: str = "路径约束集合不可满足 (UNSAT)"


@dataclass(slots=True)
class FunctionAnalysis:
    """单个目标函数的 AST 静态分析结果。"""

    name: str
    qualname: str
    lineno: int
    end_lineno: int
    params: list[ParamSpec] = field(default_factory=list)
    int_constants: list[int] = field(default_factory=list)
    float_constants: list[float] = field(default_factory=list)
    str_constants: list[str] = field(default_factory=list)
    branch_constraints: list[BranchConstraint] = field(default_factory=list)
    branch_count: int = 0
    is_public: bool = True


@dataclass(slots=True)
class Seed:
    """模糊测试语料种子。"""

    args: dict[str, Any]
    source: str = "random"  # "random" | "ast" | "z3" | "mutated" | "default"
    energy: int = 1
    discovered_branches: int = 0


@dataclass(slots=True)
class CrashRecord:
    """去重后的异常崩溃与动态诊断记录。"""

    signature: str
    function_name: str
    exception_type: str
    exception_message: str
    location: str
    original_args: dict[str, Any]
    minimized_args: dict[str, Any]
    traceback_text: str
    snoop_trace: str = ""
    repro_script: str = ""
    discovered_at_iter: int = 0
    discovered_at_sec: float = 0.0
    seed_source: str = "unknown"


@dataclass(slots=True)
class FuzzConfig:
    """模糊测试运行配置。"""

    mode: str = "hybrid"  # "random" | "ast" | "hybrid"
    iterations: int = 500
    timeout_per_exec: float = 0.5
    max_total_seconds: float = 15.0
    random_seed: int = 42
    max_str_len: int = 128
    expected_exceptions: tuple[str, ...] = ("ValueError",)
    enable_shrink: bool = True
    enable_snoop: bool = True
    snoop_depth: int = 1
    sample_interval: int = 20


@dataclass(slots=True)
class FuzzReport:
    """单次模糊测试实验汇总报告。"""

    target_name: str
    mode: str
    iterations_run: int
    elapsed_seconds: float
    total_branches: int
    covered_branches: int
    branch_coverage: float
    z3_seeds_generated: int
    dead_branches: list[DeadBranch] = field(default_factory=list)
    crashes: list[CrashRecord] = field(default_factory=list)
    coverage_timeline: list[dict[str, Any]] = field(default_factory=list)
    corpus_size: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_name": self.target_name,
            "mode": self.mode,
            "iterations_run": self.iterations_run,
            "elapsed_seconds": round(self.elapsed_seconds, 4),
            "total_branches": self.total_branches,
            "covered_branches": self.covered_branches,
            "branch_coverage": round(self.branch_coverage, 4),
            "z3_seeds_generated": self.z3_seeds_generated,
            "dead_branch_count": len(self.dead_branches),
            "dead_branches": [
                {
                    "function": d.function_name,
                    "branch_id": d.branch_id,
                    "lineno": d.lineno,
                    "conditions": d.conditions,
                    "reason": d.reason,
                }
                for d in self.dead_branches
            ],
            "unique_crashes": len(self.crashes),
            "crashes": [
                {
                    "signature": c.signature,
                    "function": c.function_name,
                    "exception_type": c.exception_type,
                    "exception_message": c.exception_message,
                    "location": c.location,
                    "minimized_args": {k: repr(v) for k, v in c.minimized_args.items()},
                    "discovered_at_iter": c.discovered_at_iter,
                    "discovered_at_sec": round(c.discovered_at_sec, 4),
                    "seed_source": c.seed_source,
                }
                for c in self.crashes
            ],
            "corpus_size": self.corpus_size,
            "coverage_timeline": self.coverage_timeline,
        }
