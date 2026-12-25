## Bug Report: Unhandled `ZeroDivisionError` in `evaluate_pricing_rule`

### Summary
During hybrid fuzzing with **PyConFuzz**, an unhandled `ZeroDivisionError` was triggered in `evaluate_pricing_rule` at `<__pyconfuzz_target__>:90 in evaluate_pricing_rule`.

### Environment
- **Target**: `benchmarks/targets.py` (`0.1.0`)
- **Python**: `3.11.4`
- **OS**: `Windows 10`
- **Discovery Mode / Seed Source**: `z3` (iteration #6, 0.002s)

### Minimal Reproducer
```python
"""PyConFuzz 自动生成的最小缺陷复现脚本。"""

import pysnooper
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location('target_mod', Path('C:\\Users\\tianying\\.gemini\\antigravity\\scratch\\pyconfuzz\\benchmarks\\targets.py'))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
target_func = getattr(_mod, 'evaluate_pricing_rule')

if __name__ == '__main__':
    traced = pysnooper.snoop(depth=2, color=False)(target_func)
    traced(base=689, discount=41, tier=9)
```

### Traceback
```text
Traceback (most recent call last):
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 229, in _run_loop
    _call_with_timeout_and_trace(
  File "C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\fuzzer.py", line 67, in _call_with_timeout_and_trace
    res = func(**args)
          ^^^^^^^^^^^^
  File "<__pyconfuzz_target__>", line 90, in evaluate_pricing_rule
ZeroDivisionError: integer division or modulo by zero
```

### Dynamic Variable Trace (PySnooper)
```text
Source path:... C:\Users\tianying\.gemini\antigravity\scratch\pyconfuzz\src\pyconfuzz\tracer.py
Starting var:.. call_kwargs = {'base': 689, 'discount': 41, 'tier': 9}
Starting var:.. func = <function evaluate_pricing_rule at 0x000002220DBF2B60>
14:40:00.423855 call       160     def _runner(**call_kwargs: Any) -> Any:
14:40:00.423855 line       161         return func(**call_kwargs)
14:40:00.423855 exception  161         return func(**call_kwargs)
Exception:..... ZeroDivisionError: integer division or modulo by zero
Call ended by exception
Elapsed time: 00:00:00.000000
```
