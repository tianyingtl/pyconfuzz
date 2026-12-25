"""solver.py 单元测试：验证 Z3 路径约束求解与不可达死分支识别。"""

from pathlib import Path

from pyconfuzz.analyzer import analyze_file, analyze_source
from pyconfuzz.solver import Z3ConstraintSolver


def test_z3_solves_linear_ssa_and_div_zero():
    src = """
def calc(base: int, discount: int, tier: int) -> int:
    adjusted = base * 2 - discount
    if tier == 9:
        if adjusted == 1337:
            return adjusted // (discount - 41)
    return 0
"""
    info = analyze_source(src)["calc"]
    seeds, dead = Z3ConstraintSolver().solve_function(info)
    assert dead == []
    # 验证至少有一个种子穿透 tier==9 且 base*2 - discount == 1337，且找到 discount == 41 除零点
    hit_deep = any(
        s.args["tier"] == 9 and (s.args["base"] * 2 - s.args["discount"] == 1337)
        for s in seeds
    )
    hit_div_zero = any(
        s.args["tier"] == 9
        and (s.args["base"] * 2 - s.args["discount"] == 1337)
        and s.args["discount"] == 41
        for s in seeds
    )
    assert hit_deep
    assert hit_div_zero


def test_z3_solves_string_constraints():
    src = """
def proto(payload: str) -> int:
    if payload.startswith("HDR:") and len(payload) == 12 and payload.endswith("!END"):
        return 1
    return 0
"""
    info = analyze_source(src)["proto"]
    seeds, dead = Z3ConstraintSolver().solve_function(info)
    assert dead == []
    assert any(
        isinstance(s.args["payload"], str)
        and s.args["payload"].startswith("HDR:")
        and len(s.args["payload"]) == 12
        and s.args["payload"].endswith("!END")
        for s in seeds
    )


def test_z3_detects_unreachable_dead_branches():
    bench_path = Path(__file__).resolve().parents[1] / "benchmarks" / "targets.py"
    analyses = analyze_file(bench_path)
    solver = Z3ConstraintSolver()

    _, dead_tri = solver.solve_function(analyses["check_triangle_and_ratio"])
    assert len(dead_tri) >= 1

    _, dead_price = solver.solve_function(analyses["evaluate_pricing_rule"])
    assert len(dead_price) >= 1

    proto_seeds, dead_proto = solver.solve_function(analyses["parse_protocol_frame"])
    assert dead_proto == []
    assert any(s.args["payload"] == "CMD#RESET!;" for s in proto_seeds)
