"""fuzzer.py 端到端单元测试：验证混合模糊测试相比纯随机的覆盖率与缺陷发现优势。"""

from pathlib import Path

from pyconfuzz.fuzzer import HybridFuzzer
from pyconfuzz.models import FuzzConfig


def test_hybrid_outperforms_random_on_protocol_benchmark():
    bench = Path(__file__).resolve().parents[1] / "benchmarks" / "targets.py"

    rep_rand = HybridFuzzer(
        FuzzConfig(mode="random", iterations=200, random_seed=7, enable_snoop=False)
    ).fuzz_file_function(bench, "parse_protocol_frame")

    rep_hybrid = HybridFuzzer(
        FuzzConfig(mode="hybrid", iterations=200, random_seed=7, enable_snoop=True)
    ).fuzz_file_function(bench, "parse_protocol_frame")

    assert rep_hybrid.z3_seeds_generated > 0
    assert rep_hybrid.branch_coverage > rep_rand.branch_coverage
    assert len(rep_hybrid.crashes) >= 2
    assert any(c.snoop_trace for c in rep_hybrid.crashes)


def test_hybrid_finds_ssa_pricing_crash_and_dead_branch():
    bench = Path(__file__).resolve().parents[1] / "benchmarks" / "targets.py"
    rep = HybridFuzzer(
        FuzzConfig(mode="hybrid", iterations=150, random_seed=42, enable_snoop=True)
    ).fuzz_file_function(bench, "evaluate_pricing_rule")

    assert len(rep.dead_branches) >= 1
    exc_types = {c.exception_type for c in rep.crashes}
    assert "ZeroDivisionError" in exc_types or "AssertionError" in exc_types


def test_timeout_protection_catches_infinite_loop():
    src = """
def hang(x: int) -> int:
    if x == 1:
        while True:
            x = x + 0
    return x
"""
    rep = HybridFuzzer(
        FuzzConfig(mode="hybrid", iterations=20, timeout_per_exec=0.05, enable_snoop=False)
    ).fuzz_source_function(src, "hang")

    assert any(c.exception_type == "_ExecutionTimeout" for c in rep.crashes)


def test_callable_preserves_line_coverage_on_expected_exceptions():
    def strict_parser(text: str) -> int:
        if not text:
            raise ValueError("empty")
        if text.startswith("OK"):
            return 1
        raise ValueError("bad prefix")

    rep = HybridFuzzer(
        FuzzConfig(mode="hybrid", iterations=30, expected_exceptions=("ValueError",), enable_snoop=False)
    ).fuzz_callable(strict_parser, param_overrides={"text": "str"}, extra_str_tokens=["OK"])

    assert rep.covered_branches > 0
    assert rep.crashes == []
