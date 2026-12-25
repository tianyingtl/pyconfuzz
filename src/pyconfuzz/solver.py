"""模块 2：基于 z3-solver 的路径约束求解与不可达死分支检测引擎。

职责：
1. 将 AST 路径条件与局部变量赋值链（SSA 风格）翻译为 Z3 SMT 约束（支持 Int / Real / Bool / String 理论）；
2. 求解能够穿透深层条件分支、触发除零或违背断言的高价值符号种子输入；
3. 对完整翻译且不可满足（UNSAT）的分支路径精准报告不可达死分支（DeadBranch）。
"""

from __future__ import annotations

import ast
import re
from typing import Any

import z3

from .models import BranchConstraint, DeadBranch, FunctionAnalysis, ParamSpec, Seed

_Z3_UNICODE_ESC = re.compile(r"\\u\{([0-9a-fA-F]+)\}")


def _decode_z3_string_literal(raw: str) -> str:
    """将 Z3 字符串字面量中的 \\u{xxxx} 转义还原为真实 Python Unicode 字符。"""
    return _Z3_UNICODE_ESC.sub(lambda m: chr(int(m.group(1), 16)), raw)


def _eval_z3_seq_to_str(expr: z3.ExprRef) -> str | None:
    """递归展开 Z3 5.x 字符串模型（兼容 StringVal / Concat / str.power）。"""
    simplified = z3.simplify(expr)
    if z3.is_string_value(simplified):
        return _decode_z3_string_literal(simplified.as_string())
    if z3.is_app(simplified):
        decl = simplified.decl()
        name = decl.name()
        if decl.kind() == z3.Z3_OP_SEQ_CONCAT or name == "str.++":
            parts: list[str] = []
            for child in simplified.children():
                sub = _eval_z3_seq_to_str(child)
                if sub is None:
                    return None
                parts.append(sub)
            return "".join(parts)
        if name == "str.power" and simplified.num_args() == 2:
            base = _eval_z3_seq_to_str(simplified.arg(0))
            cnt_node = z3.simplify(simplified.arg(1))
            if base is not None and z3.is_int_value(cnt_node):
                return base * max(0, min(256, cnt_node.as_long()))
    return None


class _UnsupportedExpr(Exception):
    """遇到超出当前 SMT 建模范围的表达式时抛出的内部信号。"""


def _default_for_param(param: ParamSpec) -> Any:
    if param.has_default and param.default_value is not None:
        return param.default_value
    mapping: dict[str, Any] = {
        "int": 0,
        "float": 0.0,
        "bool": False,
        "str": "",
        "bytes": b"",
        "list": [],
        "dict": {},
    }
    return mapping.get(param.type_hint, 0)


class Z3ConstraintSolver:
    """将 Python AST 路径条件翻译为 Z3 约束并求解具体输入模型。"""

    def __init__(self, timeout_ms: int = 250) -> None:
        self.timeout_ms = timeout_ms

    def _make_symbol(self, param: ParamSpec) -> z3.ExprRef | None:
        t = param.type_hint
        if t == "int":
            return z3.Int(param.name)
        if t == "float":
            return z3.Real(param.name)
        if t == "bool":
            return z3.Bool(param.name)
        if t == "str":
            return z3.String(param.name)
        # 对未知类型默认尝试按 Int 建模（若后续有字符串操作会在求解阶段捕获类型不匹配）
        if t == "Any":
            return z3.Int(param.name)
        return None

    def _to_bool(self, expr: z3.ExprRef) -> z3.BoolRef:
        if z3.is_bool(expr):
            return expr
        if z3.is_int(expr) or z3.is_real(expr):
            return expr != 0
        if z3.is_string(expr):
            return z3.Length(expr) > 0
        raise _UnsupportedExpr(f"Cannot coerce {expr} to Bool")

    def _coerce_numeric_pair(self, left: z3.ExprRef, right: z3.ExprRef) -> tuple[z3.ExprRef, z3.ExprRef]:
        if z3.is_real(left) and z3.is_int(right):
            return left, z3.ToReal(right)
        if z3.is_int(left) and z3.is_real(right):
            return z3.ToReal(left), right
        if z3.is_bool(left) and z3.is_int(right):
            return z3.If(left, 1, 0), right
        if z3.is_int(left) and z3.is_bool(right):
            return left, z3.If(right, 1, 0)
        return left, right

    def _translate_expr(self, node: ast.expr, env: dict[str, z3.ExprRef]) -> z3.ExprRef:
        if isinstance(node, ast.Constant):
            val = node.value
            if isinstance(val, bool):
                return z3.BoolVal(val)
            if isinstance(val, int):
                return z3.IntVal(val)
            if isinstance(val, float):
                return z3.RealVal(str(val))
            if isinstance(val, str):
                return z3.StringVal(val)
            raise _UnsupportedExpr(f"Unsupported constant: {val!r}")

        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            raise _UnsupportedExpr(f"Unknown symbol: {node.id}")

        if isinstance(node, ast.UnaryOp):
            operand = self._translate_expr(node.operand, env)
            if isinstance(node.op, ast.Not):
                return z3.Not(self._to_bool(operand))
            if isinstance(node.op, ast.USub):
                if z3.is_int(operand) or z3.is_real(operand):
                    return -operand
            if isinstance(node.op, ast.UAdd):
                if z3.is_int(operand) or z3.is_real(operand):
                    return operand
            raise _UnsupportedExpr(f"Unsupported unary op: {type(node.op).__name__}")

        if isinstance(node, ast.BoolOp):
            translated = [self._to_bool(self._translate_expr(v, env)) for v in node.values]
            if isinstance(node.op, ast.And):
                return z3.And(*translated)
            if isinstance(node.op, ast.Or):
                return z3.Or(*translated)
            raise _UnsupportedExpr(f"Unsupported bool op: {type(node.op).__name__}")

        if isinstance(node, ast.BinOp):
            left = self._translate_expr(node.left, env)
            right = self._translate_expr(node.right, env)
            if isinstance(node.op, ast.Add):
                if z3.is_string(left) and z3.is_string(right):
                    return z3.Concat(left, right)
                left, right = self._coerce_numeric_pair(left, right)
                return left + right
            left, right = self._coerce_numeric_pair(left, right)
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.FloorDiv) and z3.is_int(left) and z3.is_int(right):
                return left / right
            if isinstance(node.op, ast.Div):
                l_r = z3.ToReal(left) if z3.is_int(left) else left
                r_r = z3.ToReal(right) if z3.is_int(right) else right
                return l_r / r_r
            if isinstance(node.op, ast.Mod) and z3.is_int(left) and z3.is_int(right):
                return left % right
            raise _UnsupportedExpr(f"Unsupported binary op: {type(node.op).__name__}")

        if isinstance(node, ast.Compare):
            clauses: list[z3.BoolRef] = []
            left_node = node.left
            for op, right_node in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)):
                    clause = self._translate_membership(left_node, right_node, env, negated=isinstance(op, ast.NotIn))
                else:
                    l_expr = self._translate_expr(left_node, env)
                    r_expr = self._translate_expr(right_node, env)
                    l_expr, r_expr = self._coerce_numeric_pair(l_expr, r_expr)
                    clause = self._apply_compare(op, l_expr, r_expr)
                clauses.append(clause)
                left_node = right_node
            return clauses[0] if len(clauses) == 1 else z3.And(*clauses)

        if isinstance(node, ast.Call):
            return self._translate_call(node, env)

        if isinstance(node, ast.Subscript):
            val = self._translate_expr(node.value, env)
            if z3.is_string(val):
                str_len = z3.Length(val)
                if isinstance(node.slice, ast.Slice):
                    if node.slice.lower:
                        raw_lo = self._translate_expr(node.slice.lower, env)
                        lo = z3.If(raw_lo < 0, str_len + raw_lo, raw_lo)
                    else:
                        lo = z3.IntVal(0)
                    if node.slice.upper:
                        raw_hi = self._translate_expr(node.slice.upper, env)
                        hi = z3.If(raw_hi < 0, str_len + raw_hi, raw_hi)
                    else:
                        hi = str_len
                    return z3.SubString(val, lo, hi - lo)
                raw_idx = self._translate_expr(node.slice, env)
                if z3.is_int(raw_idx):
                    idx = z3.If(raw_idx < 0, str_len + raw_idx, raw_idx)
                    return z3.SubString(val, idx, z3.IntVal(1))
            raise _UnsupportedExpr("Unsupported subscript")

        raise _UnsupportedExpr(f"Unsupported AST node: {type(node).__name__}")

    def _translate_membership(
        self,
        left_node: ast.expr,
        right_node: ast.expr,
        env: dict[str, z3.ExprRef],
        negated: bool,
    ) -> z3.BoolRef:
        left = self._translate_expr(left_node, env)
        if isinstance(right_node, (ast.List, ast.Tuple, ast.Set)):
            items = [self._translate_expr(elt, env) for elt in right_node.elts]
            if not items:
                return z3.BoolVal(negated)
            options = []
            for item in items:
                l_c, i_c = self._coerce_numeric_pair(left, item)
                options.append(l_c == i_c)
            membership = z3.Or(*options)
            return z3.Not(membership) if negated else membership

        right = self._translate_expr(right_node, env)
        if z3.is_string(left) and z3.is_string(right):
            contains = z3.Contains(right, left)
            return z3.Not(contains) if negated else contains
        raise _UnsupportedExpr("Unsupported membership test")

    def _apply_compare(self, op: ast.cmpop, left: z3.ExprRef, right: z3.ExprRef) -> z3.BoolRef:
        if left.sort() != right.sort():
            raise _UnsupportedExpr(f"Sort mismatch: {left.sort()} vs {right.sort()}")
        if isinstance(op, ast.Eq):
            return left == right
        if isinstance(op, ast.NotEq):
            return left != right
        if isinstance(op, ast.Lt):
            return left < right
        if isinstance(op, ast.LtE):
            return left <= right
        if isinstance(op, ast.Gt):
            return left > right
        if isinstance(op, ast.GtE):
            return left >= right
        raise _UnsupportedExpr(f"Unsupported comparator: {type(op).__name__}")

    def _translate_call(self, node: ast.Call, env: dict[str, z3.ExprRef]) -> z3.ExprRef:
        if isinstance(node.func, ast.Name):
            if node.func.id == "len" and len(node.args) == 1:
                arg = self._translate_expr(node.args[0], env)
                if z3.is_string(arg):
                    return z3.Length(arg)
            elif node.func.id == "abs" and len(node.args) == 1:
                arg = self._translate_expr(node.args[0], env)
                if z3.is_int(arg) or z3.is_real(arg):
                    return z3.If(arg >= 0, arg, -arg)
            elif node.func.id in {"min", "max"} and len(node.args) == 2:
                a = self._translate_expr(node.args[0], env)
                b = self._translate_expr(node.args[1], env)
                a, b = self._coerce_numeric_pair(a, b)
                return z3.If(a <= b, a, b) if node.func.id == "min" else z3.If(a >= b, a, b)

        if isinstance(node.func, ast.Attribute) and len(node.args) == 1:
            recv = self._translate_expr(node.func.value, env)
            arg = self._translate_expr(node.args[0], env)
            if z3.is_string(recv) and z3.is_string(arg):
                if node.func.attr == "startswith":
                    return z3.PrefixOf(arg, recv)
                if node.func.attr == "endswith":
                    return z3.SuffixOf(arg, recv)
        raise _UnsupportedExpr(f"Unsupported call: {ast.unparse(node)}")

    def _extract_python_value(self, model: z3.ModelRef, sym: z3.ExprRef, param: ParamSpec) -> Any:
        val = model.eval(sym, model_completion=True)
        if z3.is_bool(val):
            return bool(z3.is_true(val))
        if z3.is_int_value(val):
            return val.as_long()
        if z3.is_rational_value(val):
            return float(val.numerator_as_long()) / float(val.denominator_as_long())
        if z3.is_string(val):
            decoded = _eval_z3_seq_to_str(val)
            if decoded is not None:
                return decoded
        return _default_for_param(param)

    def solve_constraint(
        self,
        params: list[ParamSpec],
        constraint: BranchConstraint,
    ) -> tuple[str, dict[str, Any] | None]:
        """对单条路径约束调用 Z3 求解，返回 (status, concrete_args)。

        status 取值：
        - "sat": 求得满足路径条件的具体参数字典
        - "unsat": 所有路径约束完整建模且被 Z3 证明不可满足（死分支）
        - "unknown": 包含未建模表达式或求解超时
        """
        param_syms: dict[str, tuple[z3.ExprRef, ParamSpec]] = {}
        env: dict[str, z3.ExprRef] = {}
        for p in params:
            sym = self._make_symbol(p)
            if sym is not None:
                param_syms[p.name] = (sym, p)
                env[p.name] = sym

        fully_translated = True
        for var_name, expr_ast in constraint.assignments:
            try:
                env[var_name] = self._translate_expr(expr_ast, env)
            except (_UnsupportedExpr, z3.Z3Exception):
                fully_translated = False
                # 无法翻译时移除旧绑定，避免使用过期值导致误报 UNSAT
                env.pop(var_name, None)

        solver = z3.Solver()
        solver.set("timeout", self.timeout_ms)
        # 给字符串参数加上合理长度上限，防止求解器构造超长病态字符串
        str_syms: list[z3.ExprRef] = []
        for sym, p in param_syms.values():
            if z3.is_string(sym):
                solver.add(z3.Length(sym) <= 64)
                str_syms.append(sym)

        added_count = 0
        for cond_ast in constraint.condition_asts:
            try:
                z3_cond = self._to_bool(self._translate_expr(cond_ast, env))
                solver.add(z3_cond)
                added_count += 1
            except (_UnsupportedExpr, z3.Z3Exception):
                fully_translated = False

        if added_count == 0:
            return "unknown", None

        # 优先在可打印 ASCII 字符集内求解字符串种子，提升可读性；若不满足则回退全字符集求解
        res = z3.unknown
        if str_syms:
            solver.push()
            printable_re = z3.Star(z3.Range(" ", "~"))
            for ssym in str_syms:
                solver.add(z3.InRe(ssym, printable_re))
            res = solver.check()
            if res != z3.sat:
                solver.pop()
                res = solver.check()
        else:
            res = solver.check()

        if res == z3.sat:
            model = solver.model()
            concrete: dict[str, Any] = {}
            for p in params:
                if p.name in param_syms:
                    sym, spec = param_syms[p.name]
                    concrete[p.name] = self._extract_python_value(model, sym, spec)
                else:
                    concrete[p.name] = _default_for_param(p)
            return "sat", concrete

        if res == z3.unsat and fully_translated:
            return "unsat", None

        return "unknown", None

    def solve_function(self, analysis: FunctionAnalysis) -> tuple[list[Seed], list[DeadBranch]]:
        """批量求解目标函数的所有路径约束，返回去重后的符号种子集合与死分支列表。"""
        seeds: list[Seed] = []
        dead_branches: list[DeadBranch] = []
        seen_inputs: set[str] = set()

        for bc in analysis.branch_constraints:
            status, args = self.solve_constraint(analysis.params, bc)
            if status == "sat" and args is not None:
                key = repr(sorted(args.items()))
                if key not in seen_inputs:
                    seen_inputs.add(key)
                    seeds.append(Seed(args=args, source="z3", energy=3))
            elif status == "unsat" and bc.kind == "branch":
                dead_branches.append(
                    DeadBranch(
                        function_name=bc.function_name,
                        branch_id=bc.branch_id,
                        lineno=bc.lineno,
                        conditions=bc.conditions,
                    )
                )

        return seeds, dead_branches
