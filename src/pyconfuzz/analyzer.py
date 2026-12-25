"""模块 1：基于 Python 标准库 ast 的静态源码分析引擎。

职责：
1. 提取公开函数签名、参数类型注解与默认值，并对无注解参数进行轻量化使用场景类型推断；
2. 挖掘函数内条件分支中的整型/浮点/字符串边界常量（自动剔除文档字符串），构建 AST 变异字典；
3. 遍历控制流提取分支路径条件树以及潜在除零/断言违背约束，供 Z3 约束求解引擎使用。
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from pathlib import Path
from typing import Any, Callable

from .models import BranchConstraint, FunctionAnalysis, ParamSpec

_STR_METHODS = frozenset(
    {
        "startswith",
        "endswith",
        "split",
        "rsplit",
        "strip",
        "lstrip",
        "rstrip",
        "lower",
        "upper",
        "replace",
        "find",
        "index",
        "encode",
        "isdigit",
        "isalpha",
        "isalnum",
    }
)


def _safe_eval_default(node: ast.expr) -> Any:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _type_from_value(val: Any) -> str:
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    if isinstance(val, bytes):
        return "bytes"
    if isinstance(val, list):
        return "list"
    if isinstance(val, dict):
        return "dict"
    return "Any"


def _normalize_annotation(ann: ast.expr | None) -> str:
    if ann is None:
        return "Any"
    raw = ast.unparse(ann).strip()
    lower = raw.lower()
    if "bool" in lower and "int" not in lower:
        return "bool"
    if lower in {"int", "optional[int]", "int | none"}:
        return "int"
    if lower in {"float", "optional[float]", "float | none"}:
        return "float"
    if lower in {"str", "optional[str]", "str | none"}:
        return "str"
    if lower in {"bytes", "bytearray"}:
        return "bytes"
    if lower.startswith("list") or lower.startswith("sequence"):
        return "list"
    if lower.startswith("dict") or lower.startswith("mapping"):
        return "dict"
    return raw


def _infer_param_types_from_body(func_node: ast.FunctionDef | ast.AsyncFunctionDef, params: list[ParamSpec]) -> None:
    """对缺少类型注解的参数，根据函数体内的调用、算术和比较操作进行启发式类型推断。"""
    unresolved = {p.name: p for p in params if p.type_hint == "Any"}
    if not unresolved:
        return

    votes: dict[str, dict[str, int]] = {name: {} for name in unresolved}

    def vote(name: str, typ: str, weight: int = 1) -> None:
        if name in votes:
            votes[name][typ] = votes[name].get(typ, 0) + weight

    for node in ast.walk(func_node):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                if node.func.attr in _STR_METHODS:
                    vote(node.func.value.id, "str", 3)
                elif node.func.attr in {"append", "extend", "pop"}:
                    vote(node.func.value.id, "list", 2)
                elif node.func.attr in {"keys", "values", "items", "get"}:
                    vote(node.func.value.id, "dict", 2)
            elif isinstance(node.func, ast.Name) and node.func.id == "len" and node.args:
                if isinstance(node.args[0], ast.Name):
                    vote(node.args[0].id, "str", 1)
        elif isinstance(node, ast.BinOp):
            if isinstance(node.op, (ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)):
                for side in (node.left, node.right):
                    if isinstance(side, ast.Name):
                        vote(side.id, "int", 2)
            elif isinstance(node.op, ast.Add):
                if isinstance(node.left, ast.Name) and isinstance(node.right, ast.Constant):
                    vote(node.left.id, _type_from_value(node.right.value), 2)
                elif isinstance(node.right, ast.Name) and isinstance(node.left, ast.Constant):
                    vote(node.right.id, _type_from_value(node.left.value), 2)
        elif isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            const_types = [
                _type_from_value(op.value)
                for op in operands
                if isinstance(op, ast.Constant) and op.value is not None
            ]
            if const_types:
                inferred = const_types[0]
                for op in operands:
                    if isinstance(op, ast.Name):
                        vote(op.id, inferred, 2)

    for name, counts in votes.items():
        if counts:
            best_type = max(counts.items(), key=lambda kv: kv[1])[0]
            unresolved[name].type_hint = best_type


def _is_docstring_expr(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _extract_constants(func_node: ast.AST) -> tuple[list[int], list[float], list[str]]:
    """收集函数 AST 中出现的所有非文档字面量常量，用于构建边界变异字典。"""
    ints: list[int] = []
    floats: list[float] = []
    strs: list[str] = []
    seen_int: set[int] = set()
    seen_float: set[float] = set()
    seen_str: set[str] = set()

    doc_nodes: set[int] = set()
    for node in ast.walk(func_node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if node.body and _is_docstring_expr(node.body[0]):
                doc_nodes.add(id(node.body[0].value))

    for node in ast.walk(func_node):
        if isinstance(node, ast.Constant) and id(node) not in doc_nodes:
            val = node.value
            if isinstance(val, bool) or val is None:
                continue
            if isinstance(val, int):
                if val not in seen_int:
                    seen_int.add(val)
                    ints.append(val)
            elif isinstance(val, float):
                if val not in seen_float:
                    seen_float.add(val)
                    floats.append(val)
            elif isinstance(val, str):
                if len(val) <= 64 and val not in seen_str:
                    seen_str.add(val)
                    strs.append(val)

    return ints, floats, strs


def _negate_expr(expr: ast.expr) -> ast.expr:
    return ast.UnaryOp(op=ast.Not(), operand=expr)


def _block_always_terminates(stmts: list[ast.stmt]) -> bool:
    """判断语句块是否必定以 return / raise 提前终止控制流。"""
    if not stmts:
        return False
    last = stmts[-1]
    if isinstance(last, (ast.Return, ast.Raise)):
        return True
    if isinstance(last, ast.If) and last.orelse:
        return _block_always_terminates(last.body) and _block_always_terminates(last.orelse)
    return False


def _extract_path_constraints(
    func_node: ast.FunctionDef | ast.AsyncFunctionDef,
    max_paths: int = 64,
    max_depth: int = 8,
) -> tuple[list[BranchConstraint], int]:
    """遍历函数控制流，收集每条分支路径的符号条件以及除零/断言违背目标。"""
    results: list[BranchConstraint] = []
    branch_counter = 0

    def emit(
        lineno: int,
        cond_asts: list[ast.expr],
        assignments: list[tuple[str, ast.expr]],
        kind: str = "branch",
    ) -> None:
        nonlocal branch_counter
        if len(results) >= max_paths:
            return
        if kind == "branch":
            branch_counter += 1
            bid = f"{func_node.name}:B{branch_counter}:L{lineno}"
        else:
            bid = f"{func_node.name}:{kind}:L{lineno}"
        results.append(
            BranchConstraint(
                function_name=func_node.name,
                branch_id=bid,
                lineno=lineno,
                conditions=[ast.unparse(c) for c in cond_asts],
                condition_asts=list(cond_asts),
                assignments=list(assignments),
                kind=kind,
            )
        )

    def scan_hazards(
        stmt: ast.stmt,
        conds: list[ast.expr],
        assigns: list[tuple[str, ast.expr]],
    ) -> None:
        """在当前路径约束下检测显式除零与断言违背约束。"""
        if isinstance(stmt, ast.Assert):
            emit(stmt.lineno, [*conds, _negate_expr(stmt.test)], assigns, kind="assert_fail")
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.BinOp) and isinstance(sub.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                if not (isinstance(sub.right, ast.Constant) and sub.right.value not in (0, 0.0)):
                    zero_cmp = ast.Compare(
                        left=sub.right,
                        ops=[ast.Eq()],
                        comparators=[ast.Constant(value=0)],
                    )
                    emit(getattr(sub, "lineno", stmt.lineno), [*conds, zero_cmp], assigns, kind="div_zero")

    def walk_block(
        stmts: list[ast.stmt],
        conds: list[ast.expr],
        assigns: list[tuple[str, ast.expr]],
        depth: int,
    ) -> None:
        if depth > max_depth or len(results) >= max_paths:
            return
        cur_conds = list(conds)
        cur_assigns = list(assigns)
        for stmt in stmts:
            if len(results) >= max_paths:
                return
            if isinstance(stmt, ast.If):
                true_conds = [*cur_conds, stmt.test]
                emit(stmt.lineno, true_conds, cur_assigns, kind="branch")
                walk_block(stmt.body, true_conds, cur_assigns, depth + 1)

                false_conds = [*cur_conds, _negate_expr(stmt.test)]
                if stmt.orelse:
                    if not (len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.If)):
                        emit(stmt.orelse[0].lineno, false_conds, cur_assigns, kind="branch")
                    walk_block(stmt.orelse, false_conds, cur_assigns, depth + 1)
                    # 若 else 必终结而 if 不终结，后续语句隐含 stmt.test 成立
                    if _block_always_terminates(stmt.orelse) and not _block_always_terminates(stmt.body):
                        cur_conds = true_conds
                    elif _block_always_terminates(stmt.body) and not _block_always_terminates(stmt.orelse):
                        cur_conds = false_conds
                else:
                    emit(stmt.lineno, false_conds, cur_assigns, kind="branch")
                    # 早退护卫条件传播：if cond: return/raise 后，后续语句必然满足 not cond
                    if _block_always_terminates(stmt.body):
                        cur_conds = false_conds
            elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                scan_hazards(stmt, cur_conds, cur_assigns)
                cur_assigns.append((stmt.targets[0].id, stmt.value))
            elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
                scan_hazards(stmt, cur_conds, cur_assigns)
                new_val = ast.BinOp(
                    left=ast.Name(id=stmt.target.id, ctx=ast.Load()),
                    op=stmt.op,
                    right=stmt.value,
                )
                cur_assigns.append((stmt.target.id, new_val))
            elif isinstance(stmt, (ast.For, ast.While)):
                scan_hazards(stmt, cur_conds, cur_assigns)
                walk_block(stmt.body, cur_conds, cur_assigns, depth + 1)
            elif isinstance(stmt, ast.Try):
                walk_block(stmt.body, cur_conds, cur_assigns, depth + 1)
                for handler in stmt.handlers:
                    walk_block(handler.body, cur_conds, cur_assigns, depth + 1)
            else:
                scan_hazards(stmt, cur_conds, cur_assigns)

    walk_block(func_node.body, [], [], 0)
    return results, branch_counter


def _extract_params(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ParamSpec]:
    args = func_node.args
    pos_args = list(args.posonlyargs) + list(args.args)
    defaults = [None] * (len(pos_args) - len(args.defaults)) + list(args.defaults)

    specs: list[ParamSpec] = []
    for arg, default_node in zip(pos_args, defaults):
        if arg.arg in {"self", "cls"}:
            continue
        has_default = default_node is not None
        default_val = _safe_eval_default(default_node) if has_default else None
        type_hint = _normalize_annotation(arg.annotation)
        if type_hint == "Any" and has_default and default_val is not None:
            type_hint = _type_from_value(default_val)
        specs.append(
            ParamSpec(
                name=arg.arg,
                type_hint=type_hint,
                has_default=has_default,
                default_value=default_val,
                kind="positional_or_keyword",
            )
        )

    for arg, default_node in zip(args.kwonlyargs, args.kw_defaults):
        has_default = default_node is not None
        default_val = _safe_eval_default(default_node) if has_default else None
        type_hint = _normalize_annotation(arg.annotation)
        if type_hint == "Any" and has_default and default_val is not None:
            type_hint = _type_from_value(default_val)
        specs.append(
            ParamSpec(
                name=arg.arg,
                type_hint=type_hint,
                has_default=has_default,
                default_value=default_val,
                kind="keyword_only",
            )
        )
    return specs


def analyze_source(source: str, include_private: bool = False) -> dict[str, FunctionAnalysis]:
    """解析 Python 源码字符串，返回模块内所有顶层函数的静态分析结果。"""
    tree = ast.parse(source)
    # 同时提取模块级常量（如关键字表、分隔符常量），补充进各函数的字典
    mod_ints: list[int] = []
    mod_floats: list[float] = []
    mod_strs: list[str] = []
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            mi, mf, ms = _extract_constants(stmt)
            mod_ints.extend(mi)
            mod_floats.extend(mf)
            mod_strs.extend(ms)

    analyses: dict[str, FunctionAnalysis] = {}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_public = not node.name.startswith("_")
        if not include_private and not is_public:
            continue

        params = _extract_params(node)
        _infer_param_types_from_body(node, params)
        f_ints, f_floats, f_strs = _extract_constants(node)
        constraints, branch_count = _extract_path_constraints(node)

        merged_ints = list(dict.fromkeys([*f_ints, *mod_ints]))
        merged_floats = list(dict.fromkeys([*f_floats, *mod_floats]))
        merged_strs = list(dict.fromkeys([*f_strs, *mod_strs]))

        analyses[node.name] = FunctionAnalysis(
            name=node.name,
            qualname=node.name,
            lineno=node.lineno,
            end_lineno=node.end_lineno or node.lineno,
            params=params,
            int_constants=merged_ints,
            float_constants=merged_floats,
            str_constants=merged_strs,
            branch_constraints=constraints,
            branch_count=branch_count,
            is_public=is_public,
        )
    return analyses


def analyze_file(path: str | Path, include_private: bool = False) -> dict[str, FunctionAnalysis]:
    """解析本地 Python 文件并返回函数静态分析映射。"""
    source = Path(path).read_text(encoding="utf-8")
    return analyze_source(source, include_private=include_private)


def analyze_callable(func: Callable[..., Any]) -> FunctionAnalysis:
    """分析任意已加载的 Python 可调用对象；无法获取源码时回退至 inspect.signature。"""
    name = getattr(func, "__name__", repr(func))
    qualname = getattr(func, "__qualname__", name)
    try:
        raw_src = inspect.getsource(func)
        dedented = textwrap.dedent(raw_src)
        parsed = analyze_source(dedented, include_private=True)
        if name in parsed:
            analysis = parsed[name]
            analysis.qualname = qualname
            return analysis
    except (OSError, TypeError, IndentationError, SyntaxError):
        pass

    # 回退：通过 inspect.signature 提取参数信息（支持 C 扩展与动态包装函数）
    params: list[ParamSpec] = []
    try:
        sig = inspect.signature(func)
        for p in sig.parameters.values():
            if p.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue
            has_def = p.default is not inspect.Parameter.empty
            def_val = p.default if has_def else None
            ann = "Any"
            if p.annotation is not inspect.Parameter.empty:
                ann = p.annotation.__name__ if isinstance(p.annotation, type) else str(p.annotation)
            elif has_def and def_val is not None:
                ann = _type_from_value(def_val)
            params.append(
                ParamSpec(
                    name=p.name,
                    type_hint=ann,
                    has_default=has_def,
                    default_value=def_val,
                )
            )
    except (ValueError, TypeError):
        pass

    return FunctionAnalysis(
        name=name,
        qualname=qualname,
        lineno=0,
        end_lineno=0,
        params=params,
        is_public=not name.startswith("_"),
    )
