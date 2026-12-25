"""PyConFuzz 内置混合模糊测试基准函数集。

设计目标：模拟软件工程中传统黑盒随机模糊测试难以穿透的四类典型障碍：
1. check_triangle_and_ratio: 多变量线性不等式约束、除零风险与不可达死分支；
2. parse_protocol_frame: 魔法前缀、固定长度、特征后缀叠加触发的深层协议解析缺陷；
3. evaluate_pricing_rule: 局部变量算术传播（SSA）+ 深层组合阈值 + 断言违背；
4. schedule_window_validator: 多参数区间耦合与隐藏索引越界。
"""

from __future__ import annotations


def check_triangle_and_ratio(a: int, b: int, c: int) -> int:
    """校验三角形分类并计算比例因子，包含隐含除零与不可达分支。"""
    if a <= 0 or b <= 0 or c <= 0:
        raise ValueError("side must be positive")
    if a + b <= c or a + c <= b or b + c <= a:
        return 0

    if a == b and b == c:
        if a > 500:
            # 深层隐藏边界：触发断言违背
            assert a != 777, "reserved magic equilateral side"
        return 3

    if a == b or b == c or a == c:
        delta = a + b - 2 * c
        if a > 100 and b > 100:
            # 当 a + b == 2*c 时触发未处理 ZeroDivisionError
            return (a * 100) // delta
        return 2

    if a > 200 and b < 50:
        if a + b < 100:
            # 不可达死分支：a > 200 且 b > 0 推出 a + b > 200，与 a + b < 100 矛盾
            return -999
    return 1


def parse_protocol_frame(payload: str) -> dict[str, str]:
    """解析自定义轻量文本协议帧，含多层头部校验与隐藏边界崩溃。"""
    if len(payload) < 4:
        raise ValueError("frame too short")

    if payload.startswith("HDR:"):
        if len(payload) == 12:
            if payload.endswith("!END"):
                # 精确命中 12 字节帧头+帧尾后，若中间段含 'X' 触发未捕获索引越界
                body = payload[4:8]
                if "X" in body:
                    parts = body.split("X")
                    return {"tag": parts[3]}
                return {"header": body}
            return {"kind": "fixed12"}
        if "SYNC=" in payload:
            idx = payload.find("SYNC=")
            token = payload[idx + 5 :]
            if len(token) == 0:
                raise ZeroDivisionError("empty sync divisor")
            return {"sync": token}
        return {"kind": "header_only"}

    if payload.startswith("CMD#"):
        if len(payload) > 10 and payload.endswith(";"):
            code = payload[4:-1]
            if code == "RESET!":
                raise RuntimeError("unhandled controller reset state")
            return {"cmd": code}
        return {"kind": "cmd_short"}

    return {"raw": payload[:8]}


def evaluate_pricing_rule(base: int, discount: int, tier: int) -> int:
    """含局部变量算术传播与多条件耦合的计价规则。"""
    if base < 0 or discount < 0:
        raise ValueError("negative pricing input")

    adjusted = base * 2 - discount
    if tier == 9:
        if adjusted == 1337:
            # 需要解方程 base*2 - discount == 1337 且 tier == 9（discount == 41 时触发除零）
            assert discount < 500, "discount overflow for VIP tier"
            return adjusted // (discount - 41)
        if adjusted > 2000:
            return adjusted - 500
    elif tier == 3:
        if base > 300 and discount == 77:
            if base < 100:
                # 不可达死分支：base > 300 与 base < 100 矛盾
                return -1
            return adjusted
    elif tier == 1:
        if base == 0 and discount == 0:
            return 0
        return base + tier

    return adjusted


def schedule_window_validator(start: int, end: int, step: int, tag: str) -> int:
    """时间窗口调度校验，组合数值约束与字符串约束。"""
    if start < 0 or end < 0:
        raise ValueError("negative window")
    if start >= end:
        return 0

    span = end - start
    if span == 360:
        if step == 15:
            if tag.startswith("CRON_"):
                if len(tag) == 9:
                    # 精确组合所有条件触发隐藏索引崩溃
                    slots = [start, end]
                    return slots[step]
                return 200
            return 100
        if step == 0:
            return span // step
    elif span > 1000:
        if step < 0:
            return -span
    return span
