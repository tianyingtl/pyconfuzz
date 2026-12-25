"""模块 3：基于 LibCST 的无损源码插桩与诊断脚本生成引擎。

职责：
1. 在保留原代码注释、空行与缩进风格的前提下，利用 LibCST 向目标函数分支注入轻量覆盖探针；
2. 生成标准 unified diff，并支持在内存隔离命名空间中直接编译加载插桩模块；
3. 利用 LibCST 无损向崩溃函数注入 @pysnooper.snoop 装饰器，或生成独立可运行的最小复现脚本。
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider

PROBE_FN_NAME = "__pyconfuzz_hit__"


@dataclass(slots=True)
class BranchSite:
    """插桩分支探针元信息。"""

    branch_id: int
    function_name: str
    lineno: int
    kind: str  # "entry" | "if_true" | "if_false" | "else" | "except" | "loop"


@dataclass(slots=True)
class InstrumentationResult:
    """LibCST 插桩结果封装。"""

    original_source: str
    instrumented_source: str
    branches: list[BranchSite] = field(default_factory=list)
    diff_text: str = ""

    def branches_for_function(self, func_name: str) -> set[int]:
        return {b.branch_id for b in self.branches if b.function_name == func_name}


def _make_probe_stmt(branch_id: int) -> cst.SimpleStatementLine:
    return cst.SimpleStatementLine(
        body=[
            cst.Expr(
                value=cst.Call(
                    func=cst.Name(PROBE_FN_NAME),
                    args=[cst.Arg(value=cst.Integer(str(branch_id)))],
                )
            )
        ]
    )


def _is_docstring_stmt(stmt: cst.BaseStatement) -> bool:
    if isinstance(stmt, cst.SimpleStatementLine) and len(stmt.body) == 1:
        expr = stmt.body[0]
        if isinstance(expr, cst.Expr) and isinstance(expr.value, cst.SimpleString):
            return True
    return False


def _prepend_probe_to_block(
    block: cst.BaseSuite,
    branch_id: int,
    skip_docstring: bool = False,
) -> cst.BaseSuite:
    probe = _make_probe_stmt(branch_id)
    if isinstance(block, cst.IndentedBlock):
        stmts = list(block.body)
        insert_idx = 1 if (skip_docstring and stmts and _is_docstring_stmt(stmts[0])) else 0
        stmts.insert(insert_idx, probe)
        return block.with_changes(body=stmts)
    if isinstance(block, cst.SimpleStatementSuite):
        probe_small = cst.Expr(
            value=cst.Call(
                func=cst.Name(PROBE_FN_NAME),
                args=[cst.Arg(value=cst.Integer(str(branch_id)))],
            )
        )
        return block.with_changes(body=[probe_small, *list(block.body)])
    return block


class _BranchInstrumenter(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, target_functions: set[str] | None = None) -> None:
        super().__init__()
        self.target_functions = target_functions
        self.func_stack: list[str] = []
        self.branches: list[BranchSite] = []
        self._next_id = 1

    def _active_func(self) -> str | None:
        if not self.func_stack:
            return None
        top = self.func_stack[-1]
        if self.target_functions is not None and top not in self.target_functions:
            return None
        return top

    def _alloc(self, node: cst.CSTNode, func_name: str, kind: str) -> int:
        pos = self.get_metadata(PositionProvider, node, default=None)
        lineno = pos.start.line if pos else 0
        bid = self._next_id
        self._next_id += 1
        self.branches.append(BranchSite(branch_id=bid, function_name=func_name, lineno=lineno, kind=kind))
        return bid

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        self.func_stack.append(node.name.value)
        return True

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        func_name = self.func_stack.pop()
        if self.target_functions is not None and func_name not in self.target_functions:
            return updated_node
        bid = self._alloc(original_node, func_name, "entry")
        new_body = _prepend_probe_to_block(updated_node.body, bid, skip_docstring=True)
        return updated_node.with_changes(body=new_body)

    def leave_If(self, original_node: cst.If, updated_node: cst.If) -> cst.If:
        func_name = self._active_func()
        if func_name is None:
            return updated_node
        true_id = self._alloc(original_node, func_name, "if_true")
        new_body = _prepend_probe_to_block(updated_node.body, true_id)

        new_orelse = updated_node.orelse
        if new_orelse is None:
            # 补齐隐式假分支探针，使 True/False 分支均可精确度量
            false_id = self._alloc(original_node, func_name, "if_false")
            new_orelse = cst.Else(body=cst.IndentedBlock(body=[_make_probe_stmt(false_id)]))
        elif isinstance(new_orelse, cst.Else):
            else_id = self._alloc(original_node.orelse or original_node, func_name, "else")
            new_orelse = new_orelse.with_changes(body=_prepend_probe_to_block(new_orelse.body, else_id))

        return updated_node.with_changes(body=new_body, orelse=new_orelse)

    def leave_ExceptHandler(
        self,
        original_node: cst.ExceptHandler,
        updated_node: cst.ExceptHandler,
    ) -> cst.ExceptHandler:
        func_name = self._active_func()
        if func_name is None:
            return updated_node
        bid = self._alloc(original_node, func_name, "except")
        return updated_node.with_changes(body=_prepend_probe_to_block(updated_node.body, bid))

    def leave_For(self, original_node: cst.For, updated_node: cst.For) -> cst.For:
        func_name = self._active_func()
        if func_name is None:
            return updated_node
        bid = self._alloc(original_node, func_name, "loop")
        return updated_node.with_changes(body=_prepend_probe_to_block(updated_node.body, bid))

    def leave_While(self, original_node: cst.While, updated_node: cst.While) -> cst.While:
        func_name = self._active_func()
        if func_name is None:
            return updated_node
        bid = self._alloc(original_node, func_name, "loop")
        return updated_node.with_changes(body=_prepend_probe_to_block(updated_node.body, bid))


def instrument_source(
    source: str,
    target_functions: set[str] | None = None,
    filename: str = "<target>",
) -> InstrumentationResult:
    """对源码字符串执行 LibCST 无损分支插桩并返回结果与 Unified Diff。"""
    tree = cst.parse_module(source)
    wrapper = MetadataWrapper(tree)
    transformer = _BranchInstrumenter(target_functions=target_functions)
    modified_tree = wrapper.visit(transformer)
    instrumented = modified_tree.code

    diff_lines = difflib.unified_diff(
        source.splitlines(keepends=True),
        instrumented.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        n=2,
    )
    return InstrumentationResult(
        original_source=source,
        instrumented_source=instrumented,
        branches=transformer.branches,
        diff_text="".join(diff_lines),
    )


def instrument_file(
    path: str | Path,
    target_functions: set[str] | None = None,
) -> InstrumentationResult:
    p = Path(path)
    return instrument_source(p.read_text(encoding="utf-8"), target_functions=target_functions, filename=p.name)


def load_instrumented_namespace(
    result: InstrumentationResult,
    hit_set: set[int],
    module_name: str = "__pyconfuzz_target__",
) -> dict[str, Any]:
    """在内存隔离命名空间编译并加载插桩后的源码，注入探针回调。"""
    namespace: dict[str, Any] = {
        "__name__": module_name,
        PROBE_FN_NAME: hit_set.add,
    }
    code_obj = compile(result.instrumented_source, filename=f"<{module_name}>", mode="exec")
    exec(code_obj, namespace)
    return namespace


class _PySnooperInjector(cst.CSTTransformer):
    """使用 LibCST 无损向指定函数添加 @pysnooper.snoop 装饰器与导入语句。"""

    def __init__(self, target_func: str, depth: int = 1) -> None:
        self.target_func = target_func
        self.depth = depth
        self.injected = False
        self.has_import = False

    def visit_Import(self, node: cst.Import) -> bool:
        for alias in node.names:
            if isinstance(alias.name, cst.Name) and alias.name.value == "pysnooper":
                self.has_import = True
        return False

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        if updated_node.name.value != self.target_func:
            return updated_node
        no_space_eq = cst.AssignEqual(
            whitespace_before=cst.SimpleWhitespace(""),
            whitespace_after=cst.SimpleWhitespace(""),
        )
        decorator = cst.Decorator(
            decorator=cst.Call(
                func=cst.Attribute(value=cst.Name("pysnooper"), attr=cst.Name("snoop")),
                args=[
                    cst.Arg(keyword=cst.Name("depth"), equal=no_space_eq, value=cst.Integer(str(self.depth))),
                    cst.Arg(keyword=cst.Name("color"), equal=no_space_eq, value=cst.Name("False")),
                ],
            )
        )
        self.injected = True
        return updated_node.with_changes(decorators=[decorator, *list(updated_node.decorators)])

    def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
        if not self.injected or self.has_import:
            return updated_node
        import_stmt = cst.SimpleStatementLine(body=[cst.Import(names=[cst.ImportAlias(name=cst.Name("pysnooper"))])])
        body = list(updated_node.body)
        insert_idx = 0
        if body and _is_docstring_stmt(body[0]):
            insert_idx = 1
        while insert_idx < len(body):
            stmt = body[insert_idx]
            if isinstance(stmt, cst.SimpleStatementLine) and any(
                isinstance(s, cst.ImportFrom) and isinstance(s.module, cst.Name) and s.module.value == "__future__"
                for s in stmt.body
            ):
                insert_idx += 1
            else:
                break
        body.insert(insert_idx, import_stmt)
        return updated_node.with_changes(body=body)


def inject_pysnooper_decorator(source: str, func_name: str, depth: int = 1) -> str:
    """使用 LibCST 无损向目标函数源码注入 @pysnooper.snoop 装饰器。"""
    tree = cst.parse_module(source)
    injector = _PySnooperInjector(target_func=func_name, depth=depth)
    return tree.visit(injector).code


def build_repro_script(
    module_import_path: str,
    func_name: str,
    args: dict[str, Any],
    use_pysnooper: bool = True,
) -> str:
    """生成规范、独立可执行的最小缺陷复现 Python 脚本。"""
    call_args = ", ".join(f"{k}={v!r}" for k, v in args.items())
    lines = [
        '"""PyConFuzz 自动生成的最小缺陷复现脚本。"""',
        "",
    ]
    if use_pysnooper:
        lines.append("import pysnooper")
    if module_import_path.endswith(".py"):
        lines.extend(
            [
                "import importlib.util",
                "from pathlib import Path",
                "",
                f"_spec = importlib.util.spec_from_file_location('target_mod', Path({module_import_path!r}))",
                "_mod = importlib.util.module_from_spec(_spec)",
                "_spec.loader.exec_module(_mod)",
                f"target_func = getattr(_mod, {func_name!r})",
            ]
        )
    else:
        lines.extend(
            [
                f"from {module_import_path} import {func_name} as target_func",
            ]
        )

    lines.append("")
    if use_pysnooper:
        lines.extend(
            [
                "if __name__ == '__main__':",
                "    traced = pysnooper.snoop(depth=2, color=False)(target_func)",
                f"    traced({call_args})",
            ]
        )
    else:
        lines.extend(
            [
                "if __name__ == '__main__':",
                f"    target_func({call_args})",
            ]
        )
    return "\n".join(lines) + "\n"
