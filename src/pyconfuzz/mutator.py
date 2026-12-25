"""模块 4：类型感知与 AST 常量字典引导的结构化变异引擎。

职责：
1. 针对 int / float / bool / str / bytes / list / dict 等 Python 类型生成随机与边界输入；
2. 融合 AST 静态分析提取的常量字典，执行邻域偏移（±1）、字符串拼接、深层嵌套、控制字符注入、
   特殊 Unicode 与格式畸形变异；
3. 支持从高覆盖种子派生子代输入，服务于覆盖率引导模糊测试循环。
"""

from __future__ import annotations

import math
import random
import string
from typing import Any

from .models import FunctionAnalysis, ParamSpec, Seed

_INTERESTING_INTS = (0, 1, -1, 2, -2, 7, 8, 16, 32, 64, 100, 127, 128, 255, 256, 1024, -1024, 65535, 2**31 - 1, -(2**31))
_INTERESTING_FLOATS = (0.0, -0.0, 1.0, -1.0, 0.5, 1e-9, 1e308, -1e308, float("inf"), float("-inf"), float("nan"))
_SPECIAL_TOKENS = (
    "",
    " ",
    "\n",
    "\r\n",
    "\t",
    "\x00",
    "/",
    "\\",
    "'",
    '"',
    "`",
    "(",
    ")",
    "[",
    "]",
    "{",
    "}",
    "<",
    ">",
    ":",
    ";",
    ",",
    ".",
    "=",
    "-",
    "+",
    "*",
    "?",
    "!",
    "#",
    "@",
    "%",
    "$",
    "&",
    "|",
    "~",
    "^",
    "--",
    "/*",
    "*/",
    "\\",
    "\\n",
    "NaN",
    "null",
    "true",
    "false",
    "0",
    "-1",
    "99999999999999999999",
    "\u200b",
    "\ufeff",
    "中文",
)
_PRINTABLE = string.ascii_letters + string.digits + "_-.:/=,;()[]{}'\"\\ "


class StructuredMutator:
    """结合随机探索、AST 字典与语料种子的类型感知变异器。"""

    def __init__(
        self,
        analysis: FunctionAnalysis,
        rng: random.Random,
        use_ast_dict: bool = True,
        max_str_len: int = 128,
    ) -> None:
        self.analysis = analysis
        self.rng = rng
        self.use_ast_dict = use_ast_dict
        self.max_str_len = max_str_len

        self.int_dict: list[int] = list(_INTERESTING_INTS)
        self.float_dict: list[float] = list(_INTERESTING_FLOATS)
        self.str_dict: list[str] = list(_SPECIAL_TOKENS)

        if use_ast_dict:
            for v in analysis.int_constants:
                self.int_dict.extend((v, v - 1, v + 1, -v))
            for f in analysis.float_constants:
                self.float_dict.extend((f, f - 1.0, f + 1.0, -f))
            for s in analysis.str_constants:
                self.str_dict.append(s)
                if s:
                    self.str_dict.extend((s.upper(), s.lower(), s * 2))

        self.int_dict = list(dict.fromkeys(self.int_dict))
        self.str_dict = list(dict.fromkeys(self.str_dict))

    def build_ast_seeds(self) -> list[Seed]:
        """直接利用 AST 常量字典生成初始边界种子集合。"""
        if not self.use_ast_dict or not self.analysis.params:
            return []
        seeds: list[Seed] = []
        base = {p.name: self.default_value(p) for p in self.analysis.params}
        seeds.append(Seed(args=dict(base), source="default", energy=2))

        for p in self.analysis.params:
            candidates: list[Any] = []
            if p.type_hint == "int":
                for c in self.analysis.int_constants[:12]:
                    candidates.extend((c, c - 1, c + 1))
                candidates.extend((0, -1, 1))
            elif p.type_hint == "float":
                candidates.extend(self.analysis.float_constants[:8])
                candidates.extend((0.0, -1.0, 1.0))
            elif p.type_hint == "str":
                candidates.extend(self.analysis.str_constants[:16])
                candidates.extend(("", " ", "\x00"))
            elif p.type_hint == "bool":
                candidates.extend((True, False))

            for val in dict.fromkeys(candidates):
                row = dict(base)
                row[p.name] = val
                seeds.append(Seed(args=row, source="ast", energy=2))
        return seeds

    def default_value(self, param: ParamSpec) -> Any:
        if param.has_default and param.default_value is not None:
            return param.default_value
        t = param.type_hint
        if t == "int":
            return 0
        if t == "float":
            return 0.0
        if t == "bool":
            return False
        if t == "str":
            return ""
        if t == "bytes":
            return b""
        if t == "list":
            return []
        if t == "dict":
            return {}
        return 0

    def generate_random_args(self) -> dict[str, Any]:
        return {p.name: self._random_value(p.type_hint) for p in self.analysis.params}

    def _random_value(self, type_hint: str) -> Any:
        if type_hint == "int":
            if self.use_ast_dict and self.rng.random() < 0.45:
                return self.rng.choice(self.int_dict)
            choice = self.rng.random()
            if choice < 0.5:
                return self.rng.randint(-100, 100)
            if choice < 0.85:
                return self.rng.randint(-10000, 10000)
            return self.rng.choice(_INTERESTING_INTS)

        if type_hint == "float":
            if self.rng.random() < 0.35:
                return self.rng.choice(self.float_dict)
            return self.rng.uniform(-1000.0, 1000.0)

        if type_hint == "bool":
            return self.rng.choice((True, False))

        if type_hint == "str":
            return self._random_string()

        if type_hint == "bytes":
            return self._random_string().encode("utf-8", errors="replace")

        if type_hint == "list":
            n = self.rng.randint(0, 6)
            return [self._random_value(self.rng.choice(("int", "str"))) for _ in range(n)]

        if type_hint == "dict":
            n = self.rng.randint(0, 4)
            return {self._random_string(max_len=12): self._random_value("int") for _ in range(n)}

        # Any 类型：在常见标量间随机切换
        return self._random_value(self.rng.choice(("int", "str", "float", "bool")))

    def _random_string(self, max_len: int | None = None) -> str:
        limit = min(max_len or self.max_str_len, self.max_str_len)
        strategy = self.rng.random()
        if self.use_ast_dict and strategy < 0.45:
            parts = [self.rng.choice(self.str_dict) for _ in range(self.rng.randint(1, 5))]
            sep = self.rng.choice(("", " ", ":", "/", ",", "=", "-", "\n"))
            return sep.join(parts)[:limit]
        if strategy < 0.65:
            # 生成深层重复/括号嵌套结构，专门探测解析器递归与状态机边界
            unit = self.rng.choice(("(", "[", "{", "/*", "'", '"', "-", "\\", "a,", "0:"))
            closing = {"(": ")", "[": "]", "{": "}", "/*": "*/"}.get(unit, unit)
            depth = self.rng.randint(2, min(48, max(2, limit // 2)))
            if self.rng.random() < 0.5:
                return (unit * depth + "x" + closing * depth)[:limit]
            return (unit * depth)[:limit]
        length = self.rng.randint(0, min(32, limit))
        return "".join(self.rng.choice(_PRINTABLE) for _ in range(length))

    def mutate_args(self, base_args: dict[str, Any]) -> dict[str, Any]:
        """对已有高价值种子的部分参数施加类型感知变异。"""
        mutated = dict(base_args)
        if not self.analysis.params:
            return mutated
        # 每次随机挑选 1~2 个参数变异，保持邻域可达性
        k = 1 if len(self.analysis.params) == 1 else self.rng.randint(1, min(2, len(self.analysis.params)))
        chosen = self.rng.sample(self.analysis.params, k=k)
        for p in chosen:
            cur = mutated.get(p.name, self.default_value(p))
            mutated[p.name] = self._mutate_value(cur, p.type_hint)
        return mutated

    def _mutate_value(self, val: Any, type_hint: str) -> Any:
        if type_hint == "bool" or isinstance(val, bool):
            return not bool(val)

        if type_hint == "int" or (type_hint == "Any" and isinstance(val, int)):
            v = int(val) if isinstance(val, (int, float)) and not math.isnan(val) and not math.isinf(val) else 0
            op = self.rng.randint(0, 6)
            if op == 0:
                return v + self.rng.choice((-1, 1, -2, 2, -10, 10))
            if op == 1:
                return -v
            if op == 2:
                return v ^ (1 << self.rng.randint(0, 12))
            if op == 3:
                return v * self.rng.choice((2, 0, -1))
            if op == 4 and self.use_ast_dict:
                return self.rng.choice(self.int_dict)
            if op == 5:
                return self.rng.choice(_INTERESTING_INTS)
            return self.rng.randint(-500, 500)

        if type_hint == "float" or (type_hint == "Any" and isinstance(val, float)):
            v = float(val) if isinstance(val, (int, float)) else 0.0
            if math.isnan(v) or math.isinf(v) or self.rng.random() < 0.25:
                return self.rng.choice(self.float_dict)
            return v + self.rng.uniform(-10.0, 10.0)

        if type_hint == "str" or (type_hint == "Any" and isinstance(val, str)):
            return self._mutate_string(str(val))

        if type_hint == "bytes" or isinstance(val, bytes):
            s = val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
            return self._mutate_string(s).encode("utf-8", errors="replace")

        if type_hint == "list" or isinstance(val, list):
            lst = list(val) if isinstance(val, list) else []
            op = self.rng.randint(0, 3)
            if op == 0 and len(lst) < 12:
                lst.append(self._random_value("int"))
            elif op == 1 and lst:
                lst.pop(self.rng.randrange(len(lst)))
            elif op == 2 and lst:
                idx = self.rng.randrange(len(lst))
                lst[idx] = self._mutate_value(lst[idx], "Any")
            else:
                lst = lst[::-1]
            return lst

        return self._random_value(type_hint)

    def _mutate_string(self, s: str) -> str:
        op = self.rng.randint(0, 8)
        if op == 0:  # 插入 AST 字典/特殊 Token
            tok = self.rng.choice(self.str_dict if self.use_ast_dict else _SPECIAL_TOKENS)
            pos = self.rng.randint(0, len(s))
            res = s[:pos] + tok + s[pos:]
        elif op == 1 and s:  # 删除片段
            a = self.rng.randint(0, len(s) - 1)
            b = self.rng.randint(a + 1, len(s))
            res = s[:a] + s[b:]
        elif op == 2 and s:  # 单字符替换
            pos = self.rng.randrange(len(s))
            ch = self.rng.choice(_PRINTABLE + "\x00\n\r\t\\/'\"")
            res = s[:pos] + ch + s[pos + 1 :]
        elif op == 3 and s:  # 重复放大（触发解析嵌套/边界）
            res = s * self.rng.randint(2, 6)
        elif op == 4:  # 前缀/后缀拼接字典常量
            tok = self.rng.choice(self.str_dict if self.use_ast_dict else _SPECIAL_TOKENS)
            res = (tok + s) if self.rng.random() < 0.5 else (s + tok)
        elif op == 5 and len(s) >= 2:  # 交换相邻字符
            pos = self.rng.randrange(len(s) - 1)
            res = s[:pos] + s[pos + 1] + s[pos] + s[pos + 2 :]
        elif op == 6:  # 反转或大小写变换
            res = s[::-1] if self.rng.random() < 0.5 else s.swapcase()
        elif op == 7:  # 用字典词替换子串
            tok = self.rng.choice(self.str_dict if self.use_ast_dict else _SPECIAL_TOKENS)
            if len(s) >= 2:
                a = self.rng.randint(0, len(s) - 1)
                b = self.rng.randint(a + 1, len(s))
                res = s[:a] + tok + s[b:]
            else:
                res = tok
        else:
            res = self._random_string()
        return res[: self.max_str_len]
