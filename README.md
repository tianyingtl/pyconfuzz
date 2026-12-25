# PyConFuzz

面向 Python 开源项目的混合符号引导模糊测试与崩溃诊断工具。

- **项目仓库**: https://github.com/tianyingtl/pyconfuzz
- **已提交上游开源缺陷（实测挖掘）**: [PyCalendar/icalendar#2274](https://github.com/PyCalendar/icalendar/issues/2274)（`icalendar v7.3.3` & `main` 分支未捕获 `AttributeError`）

## 核心技术架构

本项目综合运用课程核心开源工具链，构建了完整的混合模糊测试（Hybrid Fuzzing）流水线：

1. **静态分析引擎（`ast`）**：自动提取目标函数签名、参数类型注解、分支边界常量与路径条件树。
2. **符号约束求解引擎（`z3-solver`）**：将路径条件翻译为 SMT 约束，求解深层分支触发种子并识别不可达死分支与潜在运行时错误。
3. **无损源码插桩引擎（`libcst`）**：在不破坏原代码注释与格式的前提下插入分支覆盖探针，并支持自动生成 `@pysnooper.snoop` 诊断脚本。
4. **结构化变异与覆盖率引导调度器**：融合随机变异、AST 常量字典、Z3 边界种子与覆盖率反馈语料池，实现 `random` / `ast` / `hybrid` 三模式对照。
5. **动态追踪与缺陷诊断引擎（`pysnooper`）**：结合 Delta Debugging 输入最小化与 `pysnooper` 变量级执行追踪，自动输出可提交至 GitHub 的规范 Bug Report。

## 快速开始

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

### 命令行示例

```bash
# 静态扫描目标文件并提取常量与路径条件
pyconfuzz scan benchmarks/targets.py

# 使用 Z3 求解深层分支种子并检测不可达死分支
pyconfuzz solve benchmarks/targets.py

# 使用 LibCST 对目标文件进行无损分支插桩并输出 Diff
pyconfuzz instrument benchmarks/targets.py --diff

# 运行混合模糊测试并导出崩溃诊断报告
pyconfuzz fuzz benchmarks/targets.py --func parse_packet --mode hybrid --iterations 400
```
