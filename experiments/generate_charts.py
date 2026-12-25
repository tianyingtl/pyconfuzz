"""学术论文高质量插图生成脚本（300 DPI，出版级克制中性灰阶 + 单主色风格）。

生成 5 张论文规范插图至 docs/figures/：
- fig2_1_architecture.png   : 系统总体架构图
- fig3_1_pipeline.png       : Z3 符号约束求解与覆盖反馈核心流程图
- fig5_1_convergence.png    : 内置基准三模式分支覆盖率收敛曲线（2x2）
- fig5_2_benchmark_summary.png : 内置基准最终覆盖率与缺陷检出数双联对比图
- fig5_3_oss_coverage.png   : 10 个知名 Python 开源项目源码行覆盖对比与增益图
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "experiments" / "results"
FIG_DIR = ROOT / "docs" / "figures"

# 统一中文字体与出版级基础样式
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 300
plt.rcParams["savefig.dpi"] = 300
plt.rcParams["axes.edgecolor"] = "#CBD5E1"
plt.rcParams["axes.linewidth"] = 0.8

COLOR_HYBRID = "#1D4ED8"   # 产品主色：深蓝
COLOR_AST = "#475569"      # 辅助灰蓝
COLOR_RANDOM = "#CBD5E1"   # 浅灰基线
COLOR_RANDOM_EDGE = "#94A3B8"
COLOR_ACCENT = "#B91C1C"   # 克制警示色
COLOR_BG_LIGHT = "#F8FAFC"
COLOR_BORDER = "#94A3B8"
COLOR_TEXT = "#0F172A"
COLOR_MUTED = "#475569"


def _clean_ax(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", linewidth=0.6, color="#E2E8F0", alpha=0.9)
    ax.set_axisbelow(True)


def draw_fig2_1_architecture() -> None:
    """绘制图 2.1：PyConFuzz 混合符号引导模糊测试系统总体架构图。"""
    fig, ax = plt.subplots(figsize=(10.5, 6.2))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 62)
    ax.axis("off")

    def box(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subtitle: str = "",
        fc: str = "#FFFFFF",
        ec: str = "#94A3B8",
        title_color: str = COLOR_TEXT,
        lw: float = 1.2,
    ) -> None:
        rect = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.6,rounding_size=1.4",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
        )
        ax.add_patch(rect)
        if subtitle:
            ax.text(x + w / 2, y + h * 0.65, title, ha="center", va="center", fontsize=10, fontweight="bold", color=title_color)
            ax.text(x + w / 2, y + h * 0.28, subtitle, ha="center", va="center", fontsize=8.3, color=COLOR_MUTED)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=10, fontweight="bold", color=title_color)

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str = "#475569") -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3, shrinkA=2, shrinkB=2),
        )

    # 层级背景条（淡灰阶分层，左侧预留独立层名栏避免压边）
    layers = [
        (2, 51.0, 96, 8.8, "输入层"),
        (2, 36.2, 96, 12.2, "静态分析\n与插桩层"),
        (2, 18.2, 96, 15.2, "混合模糊\n执行层"),
        (2, 2.5, 96, 13.0, "诊断输出层"),
    ]
    for lx, ly, lw_b, lh, label in layers:
        bg = patches.FancyBboxPatch(
            (lx, ly), lw_b, lh, boxstyle="round,pad=0.3,rounding_size=1.2",
            facecolor=COLOR_BG_LIGHT, edgecolor="#E2E8F0", linewidth=0.9
        )
        ax.add_patch(bg)
        ax.text(lx + 4.0, ly + lh / 2, label, ha="center", va="center", fontsize=8.6, fontweight="bold", color="#475569")

    # 顶层：目标输入
    box(16, 52.5, 32, 5.6, "本地 Python 源码模块", "待测函数 / 基准测试集", fc="#FFFFFF", ec="#64748B")
    box(56, 52.5, 34, 5.6, "知名 Python 开源项目", "sqlparse / tomlkit / dateutil / icalendar 等", fc="#FFFFFF", ec="#64748B")

    # 第二层：AST / Z3 / LibCST（三列等宽对齐）
    box(11, 38.0, 25.5, 8.6, "AST 静态分析引擎 (ast)", "签名与类型推断 · 常量词典\n路径条件树 · 早退护卫传播", fc="#FFFFFF", ec=COLOR_HYBRID, lw=1.4)
    box(40.25, 38.0, 25.5, 8.6, "Z3 约束求解引擎 (z3-solver)", "SSA 赋值翻译 · 字符串/算术求解\n深层种子合成 · 不可达死分支检测", fc="#EFF6FF", ec=COLOR_HYBRID, title_color=COLOR_HYBRID, lw=1.5)
    box(69.5, 38.0, 25.5, 8.6, "LibCST 无损插桩引擎 (libcst)", "保留注释与排版 · 分支探针注入\nUnified Diff · 装饰器无损改写", fc="#FFFFFF", ec=COLOR_HYBRID, lw=1.4)

    # 第三层：调度器、语料池、变异器与运行器
    box(11, 20.4, 25.5, 10.6, "高价值初始语料池", "Z3 符号种子 + AST 常量种子\n能量权重队列 (Energy Queue)", fc="#FFFFFF", ec="#64748B")
    box(40.25, 20.4, 25.5, 10.6, "混合模糊主调度器", "random / ast / hybrid 三模式\n覆盖率增量反馈 · 异常签名去重", fc="#EFF6FF", ec=COLOR_HYBRID, title_color=COLOR_HYBRID, lw=1.6)
    box(69.5, 20.4, 25.5, 10.6, "结构化变异与隔离执行器", "类型感知边界/嵌套畸形变异\n跨平台 trace 超时熔断保护", fc="#FFFFFF", ec="#64748B")

    # 第四层：最小化、PySnooper、报告输出
    box(11, 4.7, 25.5, 8.6, "Delta Debugging 缩减器", "二分切块与整型向零收敛\n保持异常签名不变压缩 PoC", fc="#FFFFFF", ec="#64748B")
    box(40.25, 4.7, 25.5, 8.6, "PySnooper 动态追踪器", "最小用例逐行执行追踪\n捕获崩溃前变量状态演变", fc="#FFFFFF", ec=COLOR_HYBRID, lw=1.4)
    box(69.5, 4.7, 25.5, 8.6, "多维度诊断与评测产出", "GitHub Issue Markdown 报告\n独立复现脚本 · 覆盖率时序 JSON", fc="#FFFFFF", ec="#0F172A", lw=1.3)

    # 连接箭头
    arrow(32, 52.2, 23.75, 47.2)
    arrow(73, 52.2, 82.25, 47.2)
    arrow(56, 52.2, 27.5, 47.2)
    arrow(37.1, 42.3, 39.7, 42.3, color=COLOR_HYBRID)
    arrow(23.75, 37.4, 23.75, 31.6)
    arrow(53.0, 37.4, 27.5, 31.6, color=COLOR_HYBRID)
    arrow(82.25, 37.4, 82.25, 31.6)
    arrow(37.1, 25.7, 39.7, 25.7, color=COLOR_HYBRID)
    arrow(66.3, 27.2, 69.0, 27.2, color=COLOR_HYBRID)
    arrow(69.0, 24.0, 66.3, 24.0, color="#64748B")
    arrow(53.0, 19.8, 23.75, 13.9, color=COLOR_ACCENT)
    arrow(37.1, 9.0, 39.7, 9.0)
    arrow(66.3, 9.0, 69.0, 9.0, color=COLOR_HYBRID)

    plt.tight_layout(pad=0.3)
    fig.savefig(FIG_DIR / "fig2_1_architecture.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_fig3_1_pipeline() -> None:
    """绘制图 3.1：早退护卫传播与 Z3 路径约束求解协同流程图。"""
    fig, ax = plt.subplots(figsize=(10.2, 4.4))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 44)
    ax.axis("off")

    def node(x: float, y: float, w: float, h: float, text: str, fc: str = "#FFFFFF", ec: str = "#64748B", tc: str = COLOR_TEXT, bold: bool = False) -> None:
        r = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.5,rounding_size=1.2", facecolor=fc, edgecolor=ec, linewidth=1.3)
        ax.add_patch(r)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=8.8, fontweight="bold" if bold else "normal", color=tc)

    def arr(x1: float, y1: float, x2: float, y2: float, lbl: str = "", lx: float = 0, ly: float = 0, color: str = "#475569") -> None:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=color, lw=1.25))
        if lbl:
            ax.text(lx, ly, lbl, fontsize=8, color=color, ha="center", va="center", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))

    node(2, 27, 16, 11, "1. AST 控制流遍历\n提取 If/Elif 路径\n与除零/断言点", fc="#F8FAFC", ec="#475569")
    node(23, 27, 17, 11, "2. 早退护卫传播\nif c: return/raise\n后续自动继承 not c", fc="#EFF6FF", ec=COLOR_HYBRID, tc=COLOR_HYBRID, bold=True)
    node(45, 27, 17, 11, "3. SSA 语义翻译\n局部变量赋值展开\n负切片/字符串约束", fc="#F8FAFC", ec="#475569")
    node(67, 27, 14, 11, "4. Z3 SMT 求解\n优先 ASCII 正则\n超时保护 250ms", fc="#EFF6FF", ec=COLOR_HYBRID, tc=COLOR_HYBRID, bold=True)

    # 三个分流输出
    node(85, 31, 13, 10, "SAT 可满足\n递归展开 Concat\n输出高价值种子", fc="#FFFFFF", ec=COLOR_HYBRID, tc=COLOR_HYBRID)
    node(85, 17, 13, 10, "UNSAT 且全建模\n精准判定\n不可达死分支", fc="#FEF2F2", ec=COLOR_ACCENT, tc=COLOR_ACCENT)
    node(85, 3, 13, 10, "UNKNOWN/超时\n保守跳过\n避免静态误报", fc="#F8FAFC", ec="#94A3B8", tc=COLOR_MUTED)

    # 下方反馈环
    node(45, 5, 31, 12, "5. 覆盖率反馈模糊测试主循环\nLibCST 分支探针 / sys.settrace 行覆盖\n发现新路径 -> 入池加权变异 -> 撞出崩溃", fc="#FFFFFF", ec="#0F172A")
    node(6, 5, 31, 12, "6. 最小化与 PySnooper 动态诊断\nDelta Debugging 压缩最小反例\n录制变量轨迹 -> 生成 GitHub Issue 报告", fc="#F8FAFC", ec=COLOR_HYBRID)

    arr(18.5, 32.5, 22.5, 32.5)
    arr(40.5, 32.5, 44.5, 32.5)
    arr(62.5, 32.5, 66.5, 32.5)
    arr(81.5, 34.5, 84.5, 36.0, color=COLOR_HYBRID)
    arr(81.5, 31.0, 84.5, 22.5, color=COLOR_ACCENT)
    arr(81.5, 28.0, 84.5, 9.0, color="#94A3B8")

    # SAT 种子进入模糊测试循环
    ax.annotate("", xy=(60.5, 17.5), xytext=(91.5, 30.5),
                arrowprops=dict(arrowstyle="-|>", color=COLOR_HYBRID, lw=1.25, connectionstyle="angle,angleA=-90,angleB=0,rad=6"))
    arr(44.5, 11.0, 37.5, 11.0, "崩溃输入", 41.0, 13.5, color=COLOR_ACCENT)

    plt.tight_layout(pad=0.3)
    fig.savefig(FIG_DIR / "fig3_1_pipeline.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_fig5_1_convergence(bench_data: dict) -> None:
    """绘制图 5.1：4 个内置基准下三种模式分支覆盖率随迭代次数收敛曲线（2x2）。"""
    fig, axes = plt.subplots(2, 2, figsize=(10.2, 6.6), sharex=True, sharey=True)
    titles = {
        "check_triangle_and_ratio": "(a) check_triangle_and_ratio（含 1 死分支）",
        "parse_protocol_frame": "(b) parse_protocol_frame（多层协议约束）",
        "evaluate_pricing_rule": "(c) evaluate_pricing_rule（SSA 算术 + 1 死分支）",
        "schedule_window_validator": "(d) schedule_window_validator（数值与字符串耦合）",
    }
    mode_styles = [
        ("random", "Random（纯随机基线）", "#94A3B8", "--", "o"),
        ("ast", "AST-Guided（静态常量引导）", "#475569", "-.", "s"),
        ("hybrid", "Hybrid（PyConFuzz: AST+Z3）", COLOR_HYBRID, "-", "^"),
    ]

    for ax, (fname, title) in zip(axes.flat, titles.items()):
        _clean_ax(ax)
        tdata = bench_data["targets"][fname]
        for mode, label, color, ls, marker in mode_styles:
            curve = tdata[mode]["avg_curve"]
            xs = [pt["iter"] for pt in curve]
            ys = [pt["mean_coverage"] * 100 for pt in curve]
            ax.plot(
                xs,
                ys,
                label=label,
                color=color,
                linestyle=ls,
                linewidth=2.0 if mode == "hybrid" else 1.5,
                marker=marker,
                markersize=3.6,
                markevery=2,
            )
        ax.set_title(title, fontsize=10, fontweight="bold", pad=8, color=COLOR_TEXT)
        ax.set_ylim(0, 108)
        ax.set_xlim(0, 410)

    axes[1, 0].set_xlabel("模糊测试迭代次数", fontsize=9.5)
    axes[1, 1].set_xlabel("模糊测试迭代次数", fontsize=9.5)
    axes[0, 0].set_ylabel("分支覆盖率 (%)", fontsize=9.5)
    axes[1, 0].set_ylabel("分支覆盖率 (%)", fontsize=9.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=9.2, bbox_to_anchor=(0.5, 1.02))
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(FIG_DIR / "fig5_1_convergence.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_fig5_2_benchmark_summary(bench_data: dict) -> None:
    """绘制图 5.2：内置基准最终分支覆盖率与缺陷检出数双联对比柱状图。"""
    targets = list(bench_data["targets"].keys())
    short_names = ["triangle\n& ratio", "protocol\nframe", "pricing\nrule", "schedule\nwindow"]
    x = np.arange(len(targets))
    w = 0.25

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.3))

    # 左图：最终平均分支覆盖率
    _clean_ax(ax1)
    r_cov = [bench_data["targets"][t]["random"]["mean_coverage"] * 100 for t in targets]
    a_cov = [bench_data["targets"][t]["ast"]["mean_coverage"] * 100 for t in targets]
    h_cov = [bench_data["targets"][t]["hybrid"]["mean_coverage"] * 100 for t in targets]

    b1 = ax1.bar(x - w, r_cov, w, label="Random", color=COLOR_RANDOM, edgecolor=COLOR_RANDOM_EDGE, linewidth=0.8)
    b2 = ax1.bar(x, a_cov, w, label="AST-Guided", color=COLOR_AST)
    b3 = ax1.bar(x + w, h_cov, w, label="Hybrid (PyConFuzz)", color=COLOR_HYBRID)

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax1.text(bar.get_x() + bar.get_width() / 2, h + 1.8, f"{h:.1f}%", ha="center", va="bottom", fontsize=7.6)

    ax1.set_xticks(x)
    ax1.set_xticklabels(short_names, fontsize=8.8)
    ax1.set_ylim(0, 114)
    ax1.set_ylabel("平均分支覆盖率 (%)", fontsize=9.5)
    ax1.set_title("(a) 最终分支覆盖率对比（5 组种子均值）", fontsize=10, fontweight="bold", pad=8)

    # 右图：唯一崩溃发现数
    _clean_ax(ax2)
    r_cr = [bench_data["targets"][t]["random"]["mean_crashes"] for t in targets]
    a_cr = [bench_data["targets"][t]["ast"]["mean_crashes"] for t in targets]
    h_cr = [bench_data["targets"][t]["hybrid"]["mean_crashes"] for t in targets]

    c1 = ax2.bar(x - w, r_cr, w, label="Random", color=COLOR_RANDOM, edgecolor=COLOR_RANDOM_EDGE, linewidth=0.8)
    c2 = ax2.bar(x, a_cr, w, label="AST-Guided", color=COLOR_AST)
    c3 = ax2.bar(x + w, h_cr, w, label="Hybrid (PyConFuzz)", color=COLOR_HYBRID)

    for bars in (c1, c2, c3):
        for bar in bars:
            h = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.08, f"{h:.1f}" if h % 1 else f"{int(h)}", ha="center", va="bottom", fontsize=8)

    ax2.set_xticks(x)
    ax2.set_xticklabels(short_names, fontsize=8.8)
    ax2.set_ylim(0, 3.6)
    ax2.set_ylabel("平均检出唯一崩溃数（个）", fontsize=9.5)
    ax2.set_title("(b) 隐藏缺陷检出数量对比", fontsize=10, fontweight="bold", pad=8)

    handles, labels = ax1.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=9.2, bbox_to_anchor=(0.5, 1.04))
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(FIG_DIR / "fig5_2_benchmark_summary.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_fig5_3_oss_coverage(oss_data: list[dict]) -> None:
    """绘制图 5.3：10 个知名 Python 开源项目源码行覆盖对比及增益图。"""
    # 按 Hybrid 覆盖行数降序展示，视觉层级更清爽
    ordered = sorted(oss_data, key=lambda r: r["hybrid_lines_covered"])
    labels = [f"{r['project']} (v{r['version']})" for r in ordered]
    rand_vals = [r["random_lines_covered"] for r in ordered]
    hyb_vals = [r["hybrid_lines_covered"] for r in ordered]
    gains = [r["line_gain_pct"] for r in ordered]

    y = np.arange(len(ordered))
    h = 0.36

    fig, ax = plt.subplots(figsize=(10.2, 5.8))
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", linestyle="--", linewidth=0.6, color="#E2E8F0", alpha=0.9)
    ax.set_axisbelow(True)

    ax.barh(y - h / 2, rand_vals, h, label="Random（纯随机基线）", color=COLOR_RANDOM, edgecolor=COLOR_RANDOM_EDGE, linewidth=0.8)
    ax.barh(y + h / 2, hyb_vals, h, label="Hybrid（PyConFuzz: AST 词典 + 覆盖反馈）", color=COLOR_HYBRID)

    max_v = max(hyb_vals)
    for idx, (rv, hv, g) in enumerate(zip(rand_vals, hyb_vals, gains)):
        ax.text(hv + max_v * 0.015, y[idx] + h / 2, f"{hv} 行 (+{g:.1f}%)", va="center", ha="left", fontsize=8.3, fontweight="bold", color=COLOR_HYBRID)
        ax.text(rv + max_v * 0.015, y[idx] - h / 2, f"{rv}", va="center", ha="left", fontsize=8.0, color=COLOR_MUTED)

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8.8)
    ax.set_xlim(0, max_v * 1.28)
    ax.set_xlabel("开源库内部源码执行覆盖行数（行）", fontsize=9.5)
    ax.set_title("10 个知名 Python 开源项目：Random 与 Hybrid 源码行覆盖对比", fontsize=10.5, fontweight="bold", pad=12)
    ax.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.8)

    plt.tight_layout()
    fig.savefig(FIG_DIR / "fig5_3_oss_coverage.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    bench_data = json.loads((RESULTS_DIR / "benchmark_results.json").read_text(encoding="utf-8"))
    oss_data = json.loads((RESULTS_DIR / "oss_fuzz_results.json").read_text(encoding="utf-8"))

    draw_fig2_1_architecture()
    draw_fig3_1_pipeline()
    draw_fig5_1_convergence(bench_data)
    draw_fig5_2_benchmark_summary(bench_data)
    draw_fig5_3_oss_coverage(oss_data)
    print(f"Generated 5 publication-grade figures in {FIG_DIR}")


if __name__ == "__main__":
    main()
